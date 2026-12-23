import json
from datetime import datetime, timedelta

import httpx
import pytest

from app import duties, manitto
from app.alerts import AlertRefused, AlertUnavailable, Solapi, schedule, send_due
from app.auth import add_teacher
from app.config import AlertSettings
from app.sources import KST
from conftest import World

WEDNESDAY = datetime(2026, 12, 23, 12, tzinfo=KST)
THURSDAY = WEDNESDAY + timedelta(days=1)
SATURDAY = WEDNESDAY + timedelta(days=3)


class Outbox:
    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[tuple[str, str, dict[str, str]]] = []
        self.error = error

    def send(self, phone: str, template: str, variables: dict[str, str]) -> None:
        if self.error:
            raise self.error
        self.sent.append((phone, template, variables))


def teacher(world: World, name: str, phone: str | None = None, first_sunday: str | None = None) -> int:
    with world.pool.connection() as conn:
        teacher_id = add_teacher(conn, name, name, "virtual-password", "teacher", None)
        conn.execute(
            "update teachers set phone = %s, alert_consent_on = %s, first_sunday = %s where id = %s",
            (phone, "2026-12-01" if phone else None, first_sunday, teacher_id),
        )
    return teacher_id


def remind(world: World, now: datetime) -> None:
    with world.pool.connection() as conn:
        duties.fill(conn, now.date())
        duties.schedule_reminders(conn, now, hour=10)


def test_rotation_is_fair_and_avoids_double_duty(world: World) -> None:
    for name in ("가", "나", "다"):
        teacher(world, name)
    with world.pool.connection() as conn:
        duties.fill(conn, WEDNESDAY.date())
        duties.fill(conn, WEDNESDAY.date())
        plan = duties.coming(conn, WEDNESDAY.date())
    assert len(plan) == 12
    for kind in ("prayer", "notice"):
        names = [d["teacher"] for d in plan if d["kind"] == kind]
        assert {names.count(n) for n in "가나다"} == {2}
    days = {}
    for duty in plan:
        days.setdefault(duty["held_on"], []).append(duty["teacher"])
    assert all(len(set(names)) == 2 for names in days.values())


def test_reminders_go_out_thursday_and_saturday_only_once(world: World) -> None:
    teacher(world, "가", "01000000001")
    teacher(world, "나", "01000000002")
    outbox = Outbox()
    for now in (WEDNESDAY, THURSDAY, THURSDAY, SATURDAY):
        remind(world, now)
        send_due(world.pool, outbox, now)
    assert len(outbox.sent) == 4
    phone, template, variables = outbox.sent[0]
    assert template == "duty"
    assert variables["날짜"] == "12월 27일"
    assert variables["순서"] in ("기도", "광고")


def test_not_sent_before_the_set_hour(world: World) -> None:
    teacher(world, "가", "01000000001")
    outbox = Outbox()
    early = THURSDAY.replace(hour=8)
    remind(world, early)
    send_due(world.pool, outbox, early)
    assert outbox.sent == []


def test_without_consent_nothing_leaves_the_church(world: World) -> None:
    teacher(world, "가")
    outbox = Outbox()
    remind(world, THURSDAY)
    send_due(world.pool, outbox, THURSDAY)
    assert outbox.sent == []


@pytest.mark.parametrize(("error", "runs", "state"), [(AlertRefused("거절"), 1, "failed"), (AlertUnavailable("끊김"), 2, "waiting"), (AlertUnavailable("끊김"), 3, "failed")])
def test_outages_are_retried_and_refusals_are_not(world: World, error: Exception, runs: int, state: str) -> None:
    person = teacher(world, "가", "01000000001")
    with world.pool.connection() as conn:
        schedule(conn, "k", person, "duty", {}, THURSDAY)
    for _ in range(runs):
        send_due(world.pool, Outbox(error), THURSDAY)
    with world.pool.connection() as conn:
        assert conn.execute("select state, attempts from alerts").fetchone() == {"state": state, "attempts": runs}


def test_day_old_alert_is_dropped(world: World) -> None:
    person = teacher(world, "가", "01000000001")
    with world.pool.connection() as conn:
        schedule(conn, "k", person, "duty", {}, WEDNESDAY - timedelta(days=2))
    outbox = Outbox()
    send_due(world.pool, outbox, WEDNESDAY)
    assert outbox.sent == []


def test_latest_newcomer_becomes_the_manito(world: World) -> None:
    teacher(world, "오래된", "01000000001", "2020-03-01")
    teacher(world, "최근", "01000000002", "2026-09-06")
    new = teacher(world, "신입", "01000000003", "2027-01-03")
    with world.pool.connection() as conn:
        manitto.connect(conn, new, world.settings.church.worship_starts_at, WEDNESDAY)
    outbox = Outbox()
    send_due(world.pool, outbox, WEDNESDAY)
    assert outbox.sent == [("01000000002", "manito_hello", {"이름": "최근", "신입교사": "신입"})]
    outbox.sent.clear()
    send_due(world.pool, outbox, datetime(2027, 1, 3, 10, 1, tzinfo=KST))
    assert {(phone, v["상대"], v["시각"]) for phone, _, v in outbox.sent} == {
        ("01000000002", "신입", "10:50"),
        ("01000000003", "최근", "10:50"),
    }


SETTINGS = AlertSettings("PF1", "0212345678", 10, {"duty": "KA1"})


def solapi(handler) -> Solapi:
    return Solapi(httpx.Client(transport=httpx.MockTransport(handler)), "key", "secret", SETTINGS)


def test_solapi_request_shape() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"groupInfo": {}, "failedMessageList": []})

    solapi(handler).send("01000000001", "duty", {"이름": "가"})
    [message] = json.loads(seen[0].content)["messages"]
    assert message["kakaoOptions"] == {"pfId": "PF1", "templateId": "KA1", "variables": {"#{이름}": "가"}, "disableSms": True}
    assert seen[0].headers["Authorization"].startswith("HMAC-SHA256 apiKey=key, date=")
    assert "secret" not in seen[0].headers["Authorization"]


def test_solapi_errors() -> None:
    refused = {"failedMessageList": [{"statusCode": "3040", "statusMessage": "등록되지 않은 발신번호입니다."}]}
    with pytest.raises(AlertRefused, match="발신번호"):
        solapi(lambda _: httpx.Response(200, json=refused)).send("01000000001", "duty", {})
    with pytest.raises(AlertRefused):
        solapi(lambda _: httpx.Response(200)).send("01000000001", "unknown", {})
    with pytest.raises(AlertUnavailable):
        solapi(lambda _: httpx.Response(503)).send("01000000001", "duty", {})
