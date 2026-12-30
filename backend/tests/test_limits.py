"""신청 링크를 아는 사람이 장난으로 많이 신청할 때: 안내 발송, 요청 횟수, 신청 수의 제한과 한 번에 취소."""

from dataclasses import replace

import psycopg
import pytest

from app import letters
from app.db import open_pool
from app.zones import ALBUM_ROLE, ORDER_ROLE
from conftest import DATABASE_KEY, DATABASE_URL, World
from event_help import open_camp
from order_help import Desk
from test_alerts import Outbox
from test_letters import approved_desk, box, later, todos

SAME = "010-0000-9999"


def draft(desk: Desk) -> list[dict]:
    return [letter for letter in desk.admin.get("/api/orders/letters").json() if letter["state"] == "draft"]


def age(world: World, interval: str) -> None:
    """발송한 지 그만큼 지난 것으로 만든다."""
    with world.pool.connection() as conn:
        conn.execute(
            "update letters set send_after = send_after - %(by)s::interval, started_at = started_at - %(by)s::interval", {"by": interval}
        )


# 안내 발송


def test_one_phone_gets_three_automatic_letters_a_day(world: World) -> None:
    desk, outbox = approved_desk(world), Outbox()
    made = [desk.order(phone=SAME) for _ in range(5)]
    desk.order("가상 바다")
    desk.round(outbox)
    desk.round(outbox, later())
    assert [phone for phone, _, _ in outbox.sent].count("01000009999") == 3 and len(outbox.sent) == 4
    held = draft(desk)
    assert {letter["number"] for letter in held} == {order["number"] for order in made[3:]}
    assert all("24시간" in letter["reason"] and "9999" not in letter["reason"] for letter in held)
    [title] = todos(desk, "승인을 기다리는 안내")
    assert "2건" in title
    # 사람이 승인하면 제한 없이 나가고, 할 일도 사라진다.
    desk.admin.post("/api/orders/letters/approve", json={"ids": [letter["id"] for letter in held]})
    desk.round(outbox, later())
    assert len(outbox.sent) == 6 and todos(desk, "승인을 기다리는 안내") == []
    # 하루가 지나면 다시 자동으로 나간다. 승인해서 보낸 안내는 세지 않는다.
    age(world, "25 hours")
    desk.order(phone=SAME)
    desk.round(outbox)
    desk.round(outbox, later())
    assert len(outbox.sent) == 7


def test_changing_an_order_again_and_again_does_not_get_around_the_limit(world: World) -> None:
    desk, outbox = approved_desk(world), Outbox()
    made = desk.order(phone=SAME)
    for quantity in (2, 3, 4, 5, 6):
        desk.round(outbox)
        desk.round(outbox, later())
        desk.outside.put(f"/api/my-order/{made['receipt']}", json={"quantity": quantity})
    desk.round(outbox)
    desk.round(outbox, later())
    assert len(outbox.sent) == 3 and len(draft(desk)) == 1  # 바뀌기 전의 초안은 남지 않는다.


def test_a_letter_that_was_never_sent_is_not_counted(world: World) -> None:
    desk, outbox = approved_desk(world), Outbox()
    for _ in range(3):
        gone = desk.order(phone=SAME)
        desk.round()
        desk.outside.delete(f"/api/my-order/{gone['receipt']}")
    desk.order(phone=SAME)
    desk.round(outbox)
    desk.round(outbox, later())
    assert len(outbox.sent) == 1 and draft(desk) == []


def test_a_flood_of_applications_is_held_but_payments_are_still_announced(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    assert (letters.PHONE_LIMIT, letters.CHURCH_LIMIT) == (3, 60)
    monkeypatch.setattr(letters, "CHURCH_LIMIT", 4)
    desk, outbox = approved_desk(world), Outbox()
    headers, first = desk.phone(), desk.order()
    for _ in range(5):
        desk.order()
    desk.round(outbox)
    desk.pay(headers, first["deposit_name"], 12_000)
    desk.round(outbox, later())
    desk.round(outbox, later())
    names = [name for name, state in box(desk) if state == "sent"]
    assert sorted(names) == ["신청 확인"] * 3 + ["입금 확인"]
    assert len(draft(desk)) == 2 and all("한 시간" in letter["reason"] for letter in draft(desk))
    assert "2건" in todos(desk, "승인을 기다리는 안내")[0]
    age(world, "61 minutes")
    desk.order()
    desk.round(outbox)
    desk.round(outbox, later())
    assert len(outbox.sent) == 5


def test_automatic_answers_stop_for_the_day(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """시간마다 한도를 지키며 모르는 번호를 계속 적어도 하루에 나가는 안내는 정해져 있다."""
    assert letters.DAY_LIMIT == 100
    monkeypatch.setattr(letters, "DAY_LIMIT", 3)
    desk, outbox = approved_desk(world), Outbox()
    headers, first = desk.phone(), desk.order()
    for _ in range(4):
        desk.order()
        desk.round(outbox)
        desk.round(outbox, later())
        age(world, "61 minutes")
    assert len(outbox.sent) == 3
    assert len(draft(desk)) == 2 and all("하루" in letter["reason"] for letter in draft(desk))
    # 입금 확인은 계속 나간다.
    desk.pay(headers, first["deposit_name"], 12_000)
    desk.round(outbox, later())
    desk.round(outbox, later())
    assert len(outbox.sent) == 4


def test_event_letters_follow_the_same_limits(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    camp, outbox = open_camp(world), Outbox()
    for name in ("노을", "바다", "하늘", "이슬"):
        camp.apply(f"가상 {name}", phone=SAME)
    camp.approve()
    camp.send_all(outbox)
    camp.send_all(outbox)
    assert len(outbox.sent) == 3
    [held] = draft(camp)
    assert "24시간" in held["reason"] and "초안" not in held["text"]
    camp.admin.post(f"/api/orders/letters/{held['id']}/cancel")
    monkeypatch.setattr(letters, "CHURCH_LIMIT", 3)
    camp.apply("가상 새벽")
    camp.send_all(outbox)
    assert len(outbox.sent) == 3 and "한 시간" in draft(camp)[0]["reason"]


# 요청 횟수


def test_the_request_limit_survives_a_restart(world: World) -> None:
    desk = approved_desk(world)
    receipt = desk.outside.get(f"/api/order-form/{desk.token}").json()["receipt"]
    # 거절된 요청도 센다.
    codes = [desk.send(receipt, grade=9).status_code for _ in range(25)] + [desk.send(receipt).status_code for _ in range(15)]
    assert codes == [422] * 25 + [201] * 15
    desk.outside = world.guardian("10.0.0.1")
    assert desk.send(receipt).status_code == 201  # 다른 집은 막히지 않는다.
    desk.outside = world.guardian("10.9.9.9")
    for _ in range(40):
        desk.outside.delete("/api/my-order/" + "x" * 32)
    desk.outside = world.guardian("10.9.9.9")  # 서버를 다시 시작한 것과 같다.
    refused = desk.send(receipt)
    assert refused.status_code == 429 and "10분 뒤" in refused.json()["detail"]
    with world.pool.connection() as conn:
        kept = conn.execute("select who from intake.request_counts").fetchall()
        assert "10.9.9.9" not in str([bytes(row["who"]) for row in kept]) and all(len(row["who"]) == 32 for row in kept)
        conn.execute("update intake.request_counts set at = at - interval '11 minutes'")
    assert desk.send(receipt).status_code == 201
    with world.pool.connection() as conn:
        conn.execute("update intake.request_counts set at = at - interval '1 day'")
    desk.round()
    with world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from intake.request_counts").fetchone() == {"n": 0}


def test_wrong_phone_codes_are_counted_across_restarts(world: World) -> None:
    desk = approved_desk(world)
    for guess in range(10):
        world.guardian("10.9.9.9").post("/api/bank/link", json={"code": f"{guess:08}"})
    assert world.guardian("10.9.9.9").post("/api/bank/link", json={"code": "00000000"}).status_code == 429
    for guess in range(20):
        assert world.guardian().post("/api/bank/link", json={"code": f"{guess:08}"}).status_code == 401
    assert desk.outside.post("/api/bank/link", json={"code": "00000000"}).status_code == 429  # 주소를 바꿔도 모두 합해 30번


def test_the_hash_needs_the_secret(world: World) -> None:
    desk = approved_desk(world)
    desk.outside = world.guardian("10.9.9.9")
    desk.outside.delete("/api/my-order/" + "x" * 32)
    world.settings = replace(world.settings, secrets_key="another-virtual-key")
    world.guardian("10.9.9.9").delete("/api/my-order/" + "x" * 32)
    with world.pool.connection() as conn:
        assert conn.execute("select count(distinct who) as n from intake.request_counts").fetchone() == {"n": 2}


def test_only_the_order_role_can_ask_and_it_learns_only_yes_or_no(world: World) -> None:
    calls = ("select intake.count_request('x', 1, 1)", "select intake.may_order(1, '01000000001')")
    with open_pool(DATABASE_URL, role=ALBUM_ROLE, key=DATABASE_KEY) as pool:
        for call in calls:
            with pool.connection() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(call)
    with open_pool(DATABASE_URL, role=ORDER_ROLE, key=DATABASE_KEY) as pool:
        with pool.connection() as conn:
            assert [list(conn.execute(call).fetchone().values()) for call in calls] == [[True], [True]]  # type: ignore[union-attr]
        for statement in ("select * from intake.request_counts", "insert into intake.request_counts (who) values ('x')", "delete from intake.request_counts"):
            with pool.connection() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)


# 같은 번호의 신청 수


def test_one_phone_has_at_most_six_live_orders_in_one_offer(world: World) -> None:
    desk = approved_desk(world)
    made = [desk.order(phone=SAME) for _ in range(3)]
    desk.round()
    made += [desk.order(phone=SAME) for _ in range(3)]  # 옮긴 신청과 접수함의 신청을 함께 센다.
    receipt = desk.outside.get(f"/api/order-form/{desk.token}").json()["receipt"]
    refused = desk.send(receipt, phone=SAME)
    assert refused.status_code == 409 and "담당 선생님" in refused.json()["detail"]
    assert desk.send(made[0]["receipt"], phone=SAME).json()["number"] == made[0]["number"]  # 두 번 누른 것은 새 신청이 아니다.
    desk.order()  # 다른 번호
    desk.outside.delete(f"/api/my-order/{made[0]['receipt']}")
    assert desk.send(receipt, phone=SAME).status_code == 201


# 몰린 신청의 확인과 취소


def test_unpaid_applications_that_came_together_are_found_and_cancelled_at_once(world: World) -> None:
    camp = open_camp(world, capacity=12)
    headers, paid = camp.phone(), camp.apply("가상 노을")
    camp.round()
    camp.pay(headers, paid["deposit_name"], 50_000)
    with world.pool.connection() as conn:
        conn.execute("update orders set ordered_at = ordered_at - interval '3 days'")
    fake = [camp.apply("가상 거짓", phone=SAME) for _ in range(4)] + [camp.apply(f"가상 {name}") for name in ("하나", "둘", "셋", "넷")]
    camp.round()
    with world.pool.connection() as conn:
        conn.execute("update orders set ordered_at = ordered_at - interval '2 days' where number = %s", (fake[-1]["number"],))
    late = camp.apply("가상 바다")
    camp.round()
    board = camp.board()
    signs = {row["number"]: row["signs"] for row in board["applications"]}
    assert signs[paid["number"]] == [] and signs[fake[-1]["number"]] == []
    assert signs[fake[0]["number"]] == ["together", "same_phone"] and signs[late["number"]] == ["together"]

    numbers = [order["number"] for order in fake] + [paid["number"]]
    done = camp.admin.post("/api/orders/applications/cancel", json={"numbers": numbers})
    assert done.status_code == 200 and done.json()["cancelled"] == sorted(numbers[:-1])  # 입금한 신청은 취소하지 않는다.
    assert camp.states()[paid["number"]] == "paid" and camp.board()["counts"]["taken"] == 2
    back = camp.admin.post("/api/orders/applications/restore", json={"numbers": done.json()["cancelled"]}).json()
    assert back["notes"] == [] and camp.board()["counts"]["taken"] == 10
    assert set(camp.states().values()) == {"paid", "waiting"}


def test_a_passed_payment_day_is_shown_but_nothing_is_cancelled_by_itself(world: World) -> None:
    camp = open_camp(world, capacity=1)
    first, second = camp.apply(), camp.apply("가상 바다")
    camp.round()
    camp.shift(-21)  # 신청 마감이 어제
    camp.round()
    assert camp.states() == {first["number"]: "waiting", second["number"]: "queued"}  # 자리를 그대로 차지한다.
    rows = {row["number"]: row["signs"] for row in camp.board()["applications"]}
    assert rows == {first["number"]: ["late"], second["number"]: []}


def test_only_event_staff_cancel_many(world: World) -> None:
    camp, pastor = open_camp(world), world.client("pastor", "teacher")
    camp.admin.put(f"/api/teachers/{pastor.get('/api/me').json()['id']}", json={"name": "pastor", "admin": False, "roles": ["pastor"]})
    made = camp.apply()
    camp.round()
    body = {"numbers": [made["number"], 9999]}
    assert pastor.post("/api/orders/applications/cancel", json=body).status_code == 403
    assert camp.states() == {made["number"]: "waiting"}
    assert camp.admin.post("/api/orders/applications/cancel", json=body).json() == {"cancelled": [made["number"]]}
