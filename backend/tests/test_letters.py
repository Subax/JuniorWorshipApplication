"""보낼 편지함: 두 번 보내지 않고, 멈춘 이유를 보여 준다."""

import threading
from datetime import timedelta

import httpx
import pytest

from app import letters
from app.alerts import AlertNotSent, AlertRefused, AlertUnavailable, Solapi
from app.config import AlertSettings
from app.deps import now
from conftest import World
from order_help import ACCOUNT, Desk, open_desk
from test_alerts import Outbox


def approved_desk(world: World) -> Desk:
    desk = open_desk(world)
    for name in ("order_received", "order_paid"):
        desk.admin.post(f"/api/settings/alerts/{name}/approve", json={"template_id": f"KA-{name}"})
    return desk


def later(seconds: int = 11):
    return now() + timedelta(seconds=seconds)


def box(desk: Desk) -> list[tuple[str, str]]:
    return [(letter["name"], letter["state"]) for letter in desk.admin.get("/api/orders/letters").json()]


def test_both_letters_go_out_once_without_the_childs_name(world: World) -> None:
    desk, outbox = approved_desk(world), Outbox()
    headers, order = desk.phone(), desk.order()
    desk.round(outbox)
    assert outbox.sent == [] and box(desk) == [("신청 확인", "waiting")]  # 10초 동안은 취소할 수 있다.
    for _ in range(3):
        desk.round(outbox, later())
    desk.pay(headers, order["deposit_name"], 12_000)
    for _ in range(3):
        desk.round(outbox, later())
    assert [(phone, template) for phone, template, _ in outbox.sent] == [
        ("01000000001", "order_received"), ("01000000001", "order_paid"),
    ]
    number = str(order["number"])
    assert outbox.sent[0][2]["번호"] == number and outbox.sent[0][2]["계좌"] == "가상은행 000-00-000000 가상교회"
    assert "노을" not in str(outbox.sent)
    text = desk.admin.get("/api/orders/letters").json()[0]["text"]
    assert "12,000원" in text and "#{" not in text


@pytest.mark.parametrize(("connected", "reason"), [(False, "솔라피"), (True, "승인되지 않았습니다")])
def test_without_a_link_or_approval_the_letter_stops_with_a_reason(world: World, connected: bool, reason: str) -> None:
    desk, outbox = open_desk(world), Outbox()
    desk.order()
    desk.round()
    desk.round(outbox if connected else None, later())
    [letter] = desk.admin.get("/api/orders/letters").json()
    assert letter["state"] == "failed" and reason in letter["reason"]
    assert any("보내지 못한 안내" in todo["title"] for todo in desk.admin.get("/api/todos").json())
    desk.admin.post("/api/settings/alerts/order_received/approve", json={"template_id": "KA1"})
    assert desk.admin.post(f"/api/orders/letters/{letter['id']}/resend", json={}).status_code == 200
    desk.round(outbox, later())
    assert len(outbox.sent) == 1
    assert desk.admin.get("/api/todos").json() == []


def test_a_waiting_letter_can_be_cancelled_and_a_sent_one_cannot(world: World) -> None:
    desk, outbox = approved_desk(world), Outbox()
    desk.order()
    desk.round()
    [letter] = desk.admin.get("/api/orders/letters").json()
    path = f"/api/orders/letters/{letter['id']}/cancel"
    assert desk.admin.post(path).status_code == 200
    desk.round(outbox, later())
    assert outbox.sent == [] and desk.admin.post(path).status_code == 409


def test_drafts_wait_for_a_person_when_automatic_sending_is_off(world: World) -> None:
    desk, outbox = approved_desk(world), Outbox()
    desk.admin.put("/api/settings/orders", json={**ACCOUNT, "auto_send": False})
    desk.order()
    desk.round(outbox, later())
    [letter] = desk.admin.get("/api/orders/letters").json()
    assert letter["state"] == "draft" and outbox.sent == []
    assert desk.admin.post("/api/orders/letters/approve", json={"ids": [letter["id"]]}).json() == {"approved": 1}
    desk.round(outbox)
    assert outbox.sent == []
    desk.round(outbox, later())
    assert len(outbox.sent) == 1


class Crash(BaseException):
    """전원이 꺼진 것처럼 아무 처리도 하지 못하고 끝난다."""


def test_a_crash_while_sending_never_sends_twice(world: World) -> None:
    desk = approved_desk(world)
    desk.order()
    desk.round()

    class Dying(Outbox):
        def send(self, phone: str, template: str, variables: dict[str, str]) -> None:
            super().send(phone, template, variables)
            raise Crash

    dying, outbox = Dying(), Outbox()
    with pytest.raises(Crash):
        desk.round(dying, later())
    assert len(dying.sent) == 1 and box(desk) == [("신청 확인", "sending")]
    desk.round(outbox, later(20))
    assert box(desk) == [("신청 확인", "sending")]
    desk.round(outbox, later(200))
    assert outbox.sent == [] and box(desk) == [("신청 확인", "unsure")]

    [letter] = desk.admin.get("/api/orders/letters").json()
    path = f"/api/orders/letters/{letter['id']}"
    assert desk.admin.post(f"{path}/resend", json={}).status_code == 409
    assert desk.admin.post(f"{path}/settle").status_code == 200
    assert box(desk) == [("신청 확인", "sent")]


@pytest.mark.parametrize(("error", "state"), [
    (AlertRefused("거절"), "failed"), (AlertNotSent("연결 실패"), "waiting"), (AlertUnavailable("응답 오류 503"), "unsure"), (ValueError("x"), "unsure"),
])
def test_what_happens_after_each_kind_of_failure(world: World, error: Exception, state: str) -> None:
    desk, outbox = approved_desk(world), Outbox()
    desk.order()
    desk.round()
    desk.round(Outbox(error), later())
    assert box(desk) == [("신청 확인", state)]
    desk.round(outbox, later(400))
    assert len(outbox.sent) == (1 if state == "waiting" else 0)


def test_two_senders_at_once_send_each_letter_once(world: World) -> None:
    desk, outbox = approved_desk(world), Outbox()
    for _ in range(6):
        desk.order()
    desk.round()
    alerts = AlertSettings("PF", "", 10, {"order_received": "KA"})
    threads = [threading.Thread(target=letters.send_due, args=(world.pool, outbox, alerts, later())) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(outbox.sent) == 6


def test_an_outdated_letter_is_not_sent(world: World) -> None:
    desk, outbox = approved_desk(world), Outbox()
    headers, changed, gone, released = desk.phone(), desk.order(), desk.order(), desk.order()
    desk.round()
    desk.outside.put(f"/api/my-order/{changed['receipt']}", json={"quantity": 2})
    desk.outside.delete(f"/api/my-order/{gone['receipt']}")
    desk.pay(headers, released["deposit_name"], 12_000)
    [deposit] = desk.deposits()
    desk.admin.post(f"/api/orders/deposits/{deposit['id']}/release")
    desk.round(outbox, later())
    assert [(template, variables["번호"], variables["금액"]) for _, template, variables in outbox.sent] == [
        ("order_received", str(changed["number"]), "24,000")
    ]
    # 다시 연결하면 입금 확인을 한 번 보낸다.
    desk.admin.post(f"/api/orders/deposits/{deposit['id']}/link", json={"number": released["number"]})
    desk.round(outbox, later())
    desk.round(outbox, later())
    assert [template for _, template, _ in outbox.sent] == ["order_received", "order_paid"]


@pytest.mark.parametrize(("error", "certain"), [(httpx.ConnectError("x"), True), (httpx.ReadTimeout("x"), False)])
def test_only_a_failed_connection_is_surely_not_sent(error: Exception, certain: bool) -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise error

    sender = Solapi(httpx.Client(transport=httpx.MockTransport(fail)), "k", "s", AlertSettings("PF", "", 10, {"duty": "KA"}))
    with pytest.raises(AlertUnavailable) as caught:
        sender.send("01000000000", "duty", {})
    assert isinstance(caught.value, AlertNotSent) == certain
