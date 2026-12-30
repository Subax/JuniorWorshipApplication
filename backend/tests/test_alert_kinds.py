"""관리자가 직접 만든 알림: 정한 때에 한 번만 앱의 알림 창으로 전달하고, 카톡은 승인받은 문구일 때만 동의한 선생님에게 보낸다."""

from datetime import date, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import alert_kinds
from app.alerts import send_due
from app.config import AlertSettings
from app.connections import Settings
from app.links import LiveLinks
from app.sources import KST
from conftest import World

NOON = datetime(2026, 12, 30, 12, tzinfo=KST)
"""수요일."""
BASE = {"name": "교사 모임", "body": "#{이름} 선생님, 오후 2시에 모입니다.", "audience": "everyone", "repeats": "weekly", "weekday": 3, "send_at": "12:00"}


def make(admin: TestClient, status: int = 201, **changes: Any) -> int:
    answer = admin.post("/api/alert-kinds", json={**BASE, **changes})
    assert answer.status_code == status, answer.text
    return int(answer.json()["id"]) if status == 201 else 0


def change(admin: TestClient, kind: int, **changes: Any) -> None:
    answer = admin.put(f"/api/alert-kinds/{kind}", json={**BASE, **changes})
    assert answer.status_code == 200, answer.text


def listed(admin: TestClient) -> list[dict[str, Any]]:
    answer = admin.get("/api/alert-kinds")
    assert answer.status_code == 200, answer.text
    return list(answer.json()["kinds"])


def plan(world: World, kind: int, at: datetime | None) -> None:
    """시험하는 시각에 맞춰 다음에 보낼 때를 정한다."""
    with world.pool.connection() as conn:
        conn.execute("update alert_kinds set next_at = %s where id = %s", (at, kind))


def work(world: World, now: datetime) -> list[dict[str, Any]]:
    with world.pool.connection() as conn:
        alert_kinds.send_due(conn, now)
        return conn.execute("select title, receivers, sent_at from alert_sends order by id").fetchall()


def next_at(world: World, kind: int) -> datetime | None:
    with world.pool.connection() as conn:
        row = conn.execute("select next_at from alert_kinds where id = %s", (kind,)).fetchone()
    assert row is not None
    return row["next_at"]


def rule(repeats: str, **rest: Any) -> dict[str, Any]:
    return {"repeats": repeats, "send_on": None, "weekday": None, "month_day": None, "send_at": time(9), **rest}


@pytest.mark.parametrize(
    ("row", "after", "expected"),
    [
        (rule("now"), NOON, None),
        (rule("once", send_on=date(2026, 12, 31)), NOON, datetime(2026, 12, 31, 9)),
        (rule("once", send_on=date(2026, 12, 30)), NOON, None),
        (rule("weekly", weekday=3), NOON, datetime(2027, 1, 6, 9)),
        (rule("weekly", weekday=3), NOON.replace(hour=8), datetime(2026, 12, 30, 9)),
        (rule("weekly", weekday=7), NOON, datetime(2027, 1, 3, 9)),
        (rule("monthly", month_day=30), NOON, datetime(2027, 1, 30, 9)),
        (rule("monthly", month_day=31), NOON, datetime(2026, 12, 31, 9)),
        # 31일이 없는 달은 마지막 날에 보낸다.
        (rule("monthly", month_day=31), datetime(2027, 1, 31, 9, tzinfo=KST), datetime(2027, 2, 28, 9)),
        (rule("monthly", month_day=1), datetime(2026, 12, 1, 9, tzinfo=KST), datetime(2027, 1, 1, 9)),
    ],
)
def test_the_next_time(row: dict[str, Any], after: datetime, expected: datetime | None) -> None:
    assert alert_kinds.next_time(row, after) == (expected and expected.replace(tzinfo=KST))


def test_only_an_administrator_manages_them(world: World) -> None:
    kind, teacher = make(world.client()), world.client("kim", "teacher")
    for method, path, body in (
        ("GET", "", None), ("POST", "", BASE), ("PUT", f"/{kind}", BASE), ("DELETE", f"/{kind}", None), ("POST", f"/{kind}/restore", None),
        ("PUT", f"/{kind}/active", {"on": False}), ("POST", f"/{kind}/send", None), ("POST", f"/{kind}/approve", {"template_id": "KA"}),
    ):
        assert teacher.request(method, f"/api/alert-kinds{path}", json=body).status_code == 403, path


def test_one_time_is_sent_once(world: World) -> None:
    kind = make(world.client())
    plan(world, kind, NOON)
    assert work(world, NOON - timedelta(seconds=1)) == []
    for later in (0, 1, 60, 3600):
        sent = work(world, NOON + timedelta(minutes=later))
        assert [(row["title"], row["sent_at"]) for row in sent] == [("교사 모임", NOON)]
    assert next_at(world, kind) == NOON + timedelta(weeks=1)
    # 같은 때로 돌아가더라도 다시 보내지 않는다.
    plan(world, kind, NOON)
    assert len(work(world, NOON)) == 1
    assert len(work(world, NOON + timedelta(weeks=1))) == 2


def test_two_workers_do_not_send_the_same_one(world: World) -> None:
    plan(world, make(world.client()), NOON)
    with world.pool.connection() as one, world.pool.connection() as other:
        alert_kinds.send_due(one, NOON)
        alert_kinds.send_due(other, NOON)
    assert len(work(world, NOON)) == 1


def test_after_a_long_stop_only_the_last_one_is_sent(world: World) -> None:
    plan(world, make(world.client()), NOON)
    [sent] = work(world, NOON + timedelta(weeks=3, days=1))
    assert sent["sent_at"] == NOON + timedelta(weeks=3)


def test_who_receives(world: World) -> None:
    admin = world.client()
    ids = {name: int(world.client(name, "teacher").get("/api/me").json()["id"]) for name in ("kim", "lee", "gone")}
    boss = int(admin.get("/api/me").json()["id"])
    with world.pool.connection() as conn:
        conn.execute("insert into teacher_roles values (%s, 'pastor'), (%s, 'broadcast'), (%s, 'pastor')", (ids["kim"], ids["lee"], ids["gone"]))
        conn.execute("update teachers set active = false where id = %s", (ids["gone"],))
    for given, expected in (
        ({"audience": "everyone"}, {boss, ids["kim"], ids["lee"]}),
        ({"audience": "roles", "roles": ["pastor"]}, {ids["kim"]}),
        ({"audience": "roles", "roles": ["broadcast", "admin"]}, {boss, ids["lee"]}),
        ({"audience": "people", "teacher_ids": [ids["lee"], ids["gone"]]}, {ids["lee"]}),
    ):
        kind = make(admin, **given)
        plan(world, kind, NOON)
        assert set(work(world, NOON)[-1]["receivers"]) == expected, given
    # 받을 사람이 없으면 보낸 기록을 만들지 않고 다음 때로 넘어간다.
    kind, before = make(admin, audience="roles", roles=["events"]), len(work(world, NOON))
    plan(world, kind, NOON)
    assert len(work(world, NOON)) == before and next_at(world, kind) == NOON + timedelta(weeks=1)


def test_now_is_sent_at_the_next_minute_and_not_again_after_an_edit(world: World) -> None:
    admin = world.client()
    kind = make(admin, repeats="now", weekday=None, send_at=None)
    assert len(work(world, datetime.now(KST))) == 1
    change(admin, kind, repeats="now", name="교사 전체 모임")
    assert len(work(world, datetime.now(KST) + timedelta(hours=1))) == 1
    # 다시 보내려면 '지금 보내기'를 누른다. 같은 분에는 두 번 보내지 않는다.
    assert admin.post(f"/api/alert-kinds/{kind}/send").status_code == 200
    assert next_at(world, kind) is not None
    with world.pool.connection() as conn:
        conn.execute("update alert_sends set sent_at = sent_at - interval '5 minutes'")
    assert [row["title"] for row in work(world, datetime.now(KST))] == ["교사 모임", "교사 전체 모임"]
    [row] = listed(admin)
    assert row["next_at"] is None and row["last_count"] == 1


def test_an_edit_of_the_text_does_not_skip_or_move_the_time(world: World) -> None:
    admin = world.client()
    kind = make(admin)
    plan(world, kind, NOON - timedelta(minutes=1))
    change(admin, kind, body="바뀐 문구")
    assert next_at(world, kind) == NOON - timedelta(minutes=1)
    change(admin, kind, weekday=7)
    moved = next_at(world, kind)
    assert moved is not None and moved.astimezone(KST).isoweekday() == 7 and moved > datetime.now(KST)


def test_stop_and_delete_can_be_undone(world: World) -> None:
    admin = world.client()
    kind = make(admin)
    for off, on in (
        (("PUT", "/active", {"on": False}), ("PUT", "/active", {"on": True})), (("DELETE", "", None), ("POST", "/restore", None)),
    ):
        assert admin.request(off[0], f"/api/alert-kinds/{kind}{off[1]}", json=off[2]).status_code == 200
        assert next_at(world, kind) is None and work(world, datetime.now(KST) + timedelta(weeks=5)) == []
        if off[0] == "DELETE":
            assert listed(admin) == []
            assert admin.put(f"/api/alert-kinds/{kind}", json=BASE).status_code == 409
        assert admin.request(on[0], f"/api/alert-kinds/{kind}{on[1]}", json=on[2]).status_code == 200
        [row] = listed(admin)
        assert row["active"] and row["next_at"] is not None
    # 멈춘 알림은 바로 보내지 못한다.
    admin.put(f"/api/alert-kinds/{kind}/active", json={"on": False})
    assert admin.post(f"/api/alert-kinds/{kind}/send").status_code == 409


def test_a_stopped_kind_stays_stopped_when_it_is_deleted_and_restored(world: World) -> None:
    admin = world.client()
    kind = make(admin)
    admin.put(f"/api/alert-kinds/{kind}/active", json={"on": False})
    admin.delete(f"/api/alert-kinds/{kind}"), admin.post(f"/api/alert-kinds/{kind}/restore")
    [row] = listed(admin)
    assert (row["active"], row["next_at"]) == (False, None)


@pytest.mark.parametrize(
    "wrong",
    [
        {"name": " "}, {"body": ""}, {"body": "#{학생} 안녕"}, {"audience": "roles"}, {"audience": "roles", "roles": ["x"]}, {"audience": "people"},
        {"weekday": None}, {"weekday": 8}, {"send_at": None}, {"repeats": "monthly"}, {"repeats": "once"}, {"repeats": "once", "send_on": "2020-01-01"},
        {"repeats": "now", "audience": "people", "teacher_ids": [999]},
    ],
)
def test_wrong_values_are_refused(world: World, wrong: dict[str, Any]) -> None:
    make(world.client(), 422, **wrong)


def test_the_reason_is_told(world: World) -> None:
    for wrong, told in (({"audience": "people"}, "받는 사람"), ({"send_at": None}, "날짜와 시각"), ({"body": "#{학생}"}, "사용 가능: #{이름}")):
        answer = world.client().post("/api/alert-kinds", json={**BASE, **wrong})
        assert told in answer.json()["detail"]


def test_a_childs_name_is_not_kept_in_a_message(world: World) -> None:
    admin = world.client()
    admin.post("/api/students", json={"name": "가상 노을", "grade": 3, "consent_signed_on": "2026-12-01"})
    refused = admin.post("/api/alert-kinds", json={**BASE, "body": "가상 노을 어린이를 챙겨 주세요."})
    assert refused.status_code == 422 and "학생 이름" in refused.json()["detail"]
    kind = make(admin)
    assert admin.put(f"/api/alert-kinds/{kind}", json={**BASE, "name": "가상 노을 안부"}).status_code == 422


class Outbox:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, dict[str, str]]] = []

    def send(self, phone: str, template: str, variables: dict[str, str]) -> None:
        self.sent.append((phone, template, variables))


def test_a_kakao_message_needs_an_approved_text_and_consent(world: World) -> None:
    admin, kim = world.client(), world.client("kim", "teacher")
    assert kim.put("/api/me/alerts", json={"phone": "01000000001"}).status_code == 200
    kind, outbox = make(admin), Outbox()

    def send(at: datetime) -> int:
        plan(world, kind, at)
        work(world, at)
        send_due(world.pool, outbox, at)
        return len(outbox.sent)

    assert listed(admin)[0]["state"] == "미등록" and send(NOON) == 0
    assert admin.post(f"/api/alert-kinds/{kind}/approve", json={"template_id": "KA9"}).status_code == 200
    assert listed(admin)[0]["state"] == "승인"
    assert send(NOON + timedelta(days=1)) == 1
    assert outbox.sent == [("01000000001", f"kind:{kind}", {"이름": "kim 선생님"})]
    # 승인받은 문구와 달라지면 새 번호를 등록할 때까지 카톡은 보내지 않는다. 앱의 알림 창에는 나온다.
    change(admin, kind, body="바뀐 문구")
    assert listed(admin)[0]["state"] == "승인 대기" and send(NOON + timedelta(days=2)) == 1
    assert len(work(world, NOON + timedelta(days=2))) == 3
    # 문구를 원래대로 바꾸면 같은 번호를 다시 쓴다.
    change(admin, kind)
    assert send(NOON + timedelta(days=3)) == 2
    # 번호를 비우면 카톡을 멈춘다.
    admin.post(f"/api/alert-kinds/{kind}/approve", json={"template_id": ""})
    assert listed(admin)[0]["state"] == "미등록" and send(NOON + timedelta(days=4)) == 2


def test_the_sender_knows_the_approved_numbers(world: World) -> None:
    admin = world.client()
    first, second = make(admin), make(admin, name="방송 점검")
    admin.post(f"/api/alert-kinds/{first}/approve", json={"template_id": "KA9"})
    settings: Settings = world.settings
    with world.pool.connection() as conn:
        assert alert_kinds.templates(conn) == {f"kind:{first}": "KA9"}
        links = LiveLinks(settings)
        assert links.sender(conn) is None
        alerts: AlertSettings = links.alerts(conn, settings.church)
    assert alerts.templates[f"kind:{first}"] == "KA9" and f"kind:{second}" not in alerts.templates
