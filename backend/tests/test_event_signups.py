"""행사 신청: 양식, 건강 정보의 동의, 정원과 대기, 외부 역할의 권한, 역할."""

import threading
from datetime import timedelta

import psycopg
import pytest

from app.db import open_pool
from app.deps import now, today
from app.zones import ALBUM_ROLE, ORDER_ROLE
from conftest import DATABASE_URL, PASSWORD, World
from event_help import open_camp

HEALTH = {"allergies": ["땅콩"], "medicine": "저녁에 감기약", "health_agreed": True}


# 양식


def test_the_form_asks_only_what_the_event_needs(world: World) -> None:
    camp = open_camp(world, asks=["bus"])
    form = camp.outside.get(f"/api/order-form/{camp.token}").json()
    assert (form["kind"], form["name"], form["price"], form["event"]["asks"]) == ("event", "가상 겨울캠프", 50_000, ["bus"])
    assert [meal["name"] for meal in form["event"]["meals"]] == ["점심", "저녁", "아침", "점심", "아침"]
    wrong = [{"bus": None}, {"bus": True, "gender": "남"}, {"bus": True, "meals": [9999]}, {"bus": True, "quantity": 2}, {"bus": True, **HEALTH}]
    for answers in wrong:
        assert camp.send(form["receipt"], **{"quantity": 1, **answers}).status_code == 422, answers
    made = camp.send(form["receipt"], bus=True, meals=camp.meals()[:2]).json()
    assert (made["state"], made["amount"], made["deposit_name"]) == ("waiting", 50_000, f"노을{made['number']}")
    assert made["account"]["bank"] == "가상은행"
    assert [meal["chosen"] for meal in made["event"]["meals"]] == [True, True, False, False, False]
    camp.round()
    assert camp.mine(made)["event"] == made["event"]
    [row] = camp.board()["applications"]
    assert (row["child_name"], row["bus"], row["gender"], row["health_agreed"]) == ("가상 노을", True, None, False)


def test_health_answers_need_their_own_consent(world: World) -> None:
    camp = open_camp(world)
    receipt = camp.outside.get(f"/api/order-form/{camp.token}").json()["receipt"]
    base = {"gender": "여", "bus": False, "meals": []}
    assert camp.send(receipt, **base, **{**HEALTH, "health_agreed": False}).status_code == 422
    assert camp.send(receipt, **base, health_agreed=True).status_code == 422  # 동의했으면 '없음'이라도 답한다.
    camp.order(**base)  # 동의하지 않아도 신청할 수 있다.
    camp.order("가상 바다", **base, **HEALTH)
    rows = camp.board()["applications"]
    assert [(row["allergies"], row["medicine"], row["health_agreed"]) for row in rows] == [
        (None, None, False), (["땅콩"], "저녁에 감기약", True),
    ]
    with world.pool.connection() as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("update personal.event_answers set health_agreed_at = null")


def test_wrong_dates_and_used_meals_are_refused(world: World) -> None:
    camp = open_camp(world)
    start = today() + timedelta(days=30)
    for wrong in (
        {"ends_on": str(start - timedelta(days=1))}, {"closes_on": str(start + timedelta(days=1))},
        {"meals": [{"day": str(start - timedelta(days=1)), "name": "점심"}]},
        {"meals": [{"day": str(start), "name": "점심"}, {"day": str(start), "name": "점심"}]},
    ):
        assert camp.save(**wrong).status_code == 422, wrong
    first = camp.meals()[0]
    camp.apply(meals=[first])
    kept = camp.admin.get(f"{camp.path}/signup").json()["meals"]
    assert camp.save(meals=kept[1:]).status_code == 409
    assert len(camp.save(meals=kept[:1]).json()["meals"]) == 1
    assert camp.save(price=60_000).status_code == 409


def test_an_event_works_without_the_book_module_and_the_other_way_round(world: World) -> None:
    camp = open_camp(world)
    camp.apply()
    assert camp.admin.get("/api/orders/deposits").status_code == 200
    assert camp.admin.get("/api/orders/offers").json()["offers"] == []  # QT책 목록에는 나오지 않는다.
    assert camp.admin.put(f"/api/orders/offers/{camp.offer}", json={"name": "x", "price": 1, "closes_on": str(today())}).status_code == 409
    camp.admin.put("/api/settings/modules", json={"on": ["orders"]})
    assert camp.admin.get(f"{camp.path}/signup").status_code == 403
    assert camp.outside.get(f"/api/order-form/{camp.token}").status_code == 404
    assert camp.admin.get("/api/events").status_code == 200  # 기존 행사 준비는 그대로 열린다.


def test_a_free_event_is_confirmed_without_payment(world: World) -> None:
    camp = open_camp(world, price=0)
    made = camp.apply()
    assert (made["state"], made["account"], made["can_change"]) == ("received", None, True)
    camp.round()
    assert camp.states() == {made["number"]: "received"}
    camp.outside.delete(f"/api/my-order/{made['receipt']}")
    assert camp.states() == {made["number"]: "cancelled"}


# 입금


def test_a_deposit_confirms_the_place_and_a_waiting_family_is_never_auto_matched(world: World) -> None:
    camp = open_camp(world, capacity=1)
    headers, first, second = camp.phone(), camp.apply(), camp.apply("가상 바다")
    camp.round()
    camp.pay(headers, first["deposit_name"], 50_000)
    camp.pay(headers, second["deposit_name"], 50_000)
    assert camp.states() == {first["number"]: "paid", second["number"]: "queued"}
    [row] = camp.admin.get("/api/orders/deposits").json()
    assert "대기 중인 신청" in row["candidates"][0]["problems"]
    assert camp.admin.post(f"/api/orders/deposits/{row['id']}/link", json={"number": second["number"]}).status_code == 409
    # 입금한 가정의 취소는 선생님이 환불과 함께 처리한다.
    assert camp.outside.delete(f"/api/my-order/{first['receipt']}").status_code == 409


# 정원과 대기


def test_a_freed_seat_is_offered_and_not_confirmed_by_itself(world: World) -> None:
    camp = open_camp(world, capacity=2)
    a, b, c, d = (camp.apply(f"가상 {name}") for name in ("노을", "바다", "하늘", "이슬"))
    assert [order["state"] for order in (a, b, c, d)] == ["waiting", "waiting", "queued", "queued"]
    assert (c["event"]["waiting_number"], d["event"]["waiting_number"], c["account"]) == (1, 2, None)
    assert camp.outside.get(f"/api/order-form/{camp.token}").json()["event"]["full"]
    camp.round()
    assert [row["waiting_number"] for row in camp.board()["applications"]] == [None, None, 1, 2]
    camp.outside.delete(f"/api/my-order/{a['receipt']}")
    # 자리를 안내하기 전에 새로 신청한 가정이 앞지르지 못한다.
    late = camp.apply("가상 새벽")
    assert late["state"] == "queued"
    camp.round()
    assert camp.states() == {a["number"]: "cancelled", b["number"]: "waiting", c["number"]: "offered", d["number"]: "queued", late["number"]: "queued"}
    shown = camp.mine(c)
    assert shown["event"]["answer_by"] and shown["account"] is None
    assert any("자리 안내" in todo["title"] for todo in camp.admin.get("/api/todos").json())

    assert camp.outside.post(f"/api/my-order/{d['receipt']}/accept").status_code == 409
    accepted = camp.outside.post(f"/api/my-order/{c['receipt']}/accept").json()
    assert (accepted["state"], accepted["account"]["bank"]) == ("waiting", "가상은행")
    assert camp.outside.post(f"/api/my-order/{c['receipt']}/accept").status_code == 409
    camp.round()
    assert camp.states()[c["number"]] == "waiting" and camp.board()["counts"]["taken"] == 2


def test_an_unanswered_seat_goes_to_the_next_family(world: World) -> None:
    camp = open_camp(world, capacity=1)
    a, b, c = (camp.apply(f"가상 {name}") for name in ("노을", "바다", "하늘"))
    camp.round()
    camp.admin.post(f"/api/orders/applications/{a['number']}/cancel")
    camp.round()
    with world.pool.connection() as conn:
        conn.execute("update orders set offered_until = now() - interval '1 minute' where number = %s", (b["number"],))
    assert camp.outside.post(f"/api/my-order/{b['receipt']}/accept").status_code == 409
    camp.round()
    rows = {row["number"]: row for row in camp.board()["applications"]}
    assert (rows[b["number"]]["state"], rows[b["number"]]["missed"], rows[c["number"]]["state"]) == ("cancelled", True, "offered")
    assert rows[a["number"]]["missed"] is False
    # 복구한 신청은 대기의 맨 뒤로 가고, 선생님이 전화로 받은 수락을 대신 누른다.
    camp.admin.post(f"/api/orders/applications/{a['number']}/restore")
    assert camp.states()[a["number"]] == "queued"
    done = camp.admin.post(f"{camp.path}/applications/{c['number']}/accept").json()
    assert done["counts"]["taken"] == 1 and camp.states()[c["number"]] == "waiting"


def test_a_larger_capacity_also_offers_and_an_offer_can_be_declined(world: World) -> None:
    camp = open_camp(world, capacity=1)
    camp.apply()
    b, c = camp.apply("가상 바다"), camp.apply("가상 하늘")
    camp.save(capacity=2)
    assert camp.states()[b["number"]] == "offered"
    camp.admin.post(f"{camp.path}/signup/close")
    assert camp.outside.delete(f"/api/my-order/{b['receipt']}").json()["state"] == "cancelled"
    camp.round()
    assert camp.states()[c["number"]] == "offered"


def test_people_applying_at_once_never_exceed_the_capacity(world: World) -> None:
    camp = open_camp(world, capacity=5)
    first = [camp.apply(f"가상 {name}") for name in ("노을", "바다", "하늘")]
    camp.round()
    receipts = [camp.outside.get(f"/api/order-form/{camp.token}").json()["receipt"] for _ in range(16)]
    guardian = world.guardian()
    start, states = threading.Barrier(18), []

    def send(receipt: str) -> None:
        start.wait()
        answer = guardian.post(f"/api/order-form/{camp.token}", json={
            "child_name": "가상 은하", "grade": 2, "phone": "01000000001", "agreed": True, "guardian": True, "receipt": receipt,
            "gender": "여", "bus": False,
        })
        states.append(answer.json()["state"])

    def cancel() -> None:
        start.wait()
        guardian.delete(f"/api/my-order/{first[0]['receipt']}")

    def collect() -> None:
        start.wait()
        for _ in range(5):
            camp.round()

    threads = [threading.Thread(target=send, args=(receipt,)) for receipt in receipts]
    threads += [threading.Thread(target=cancel), threading.Thread(target=collect)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    camp.round()
    counts = camp.board()["counts"]
    assert len(states) == 16 and counts["taken"] <= 5
    assert counts["taken"] == counts["waiting"] + counts["offered"] == 5


# 끼니 변경


def test_guardians_change_meals_until_the_deadline(world: World) -> None:
    camp = open_camp(world, meals_lock_at=(now() + timedelta(days=10)).isoformat())
    headers, made = camp.phone(), camp.apply()
    meals = camp.meals()
    path = f"/api/my-order/{made['receipt']}/meals"
    camp.round()
    camp.pay(headers, made["deposit_name"], 50_000)
    camp.round()
    changed = camp.outside.put(path, json={"meals": meals[:1]}).json()  # 입금한 뒤에도 끼니는 바꿀 수 있다.
    assert [meal["chosen"] for meal in changed["event"]["meals"]] == [True, False, False, False, False]
    assert camp.board()["applications"][0]["meals"] == meals[:1]
    assert camp.outside.put(path, json={"meals": [9999]}).status_code == 409
    camp.save(meals_lock_at=(now() - timedelta(minutes=1)).isoformat())
    assert camp.outside.put(path, json={"meals": meals}).status_code == 409


# 권한


NEW_TABLES = (
    "personal.event_answers", "personal.receipt_photos", "event_forms", "event_meals", "event_teachers", "event_rooms", "event_places",
    "event_marks", "event_buses", "event_reviews", "event_receipts",
)


@pytest.mark.parametrize("role", [ORDER_ROLE, ALBUM_ROLE])
def test_the_outside_roles_cannot_read_event_tables(world: World, role: str) -> None:
    with open_pool(DATABASE_URL, role=role) as pool:
        for table in NEW_TABLES:
            with pool.connection() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"select * from {table}")  # type: ignore[arg-type]


def test_what_the_outside_role_reads_has_no_personal_answers(world: World) -> None:
    camp = open_camp(world)
    made = camp.apply(**HEALTH)
    camp.round()
    camp.apply("가상 바다", **HEALTH)
    with world.order_pool.connection() as conn:
        seen = "".join(str(conn.execute(f"select * from {view}").fetchall()) for view in ("order_status", "shown_events", "shown_meals"))  # type: ignore[arg-type]
    for secret in ("노을", "바다", "땅콩", "감기약", "00000001"):
        assert secret not in seen and secret not in str(camp.mine(made))


def test_each_role_sees_only_its_part(world: World) -> None:
    camp = open_camp(world)
    camp.apply()
    clients = {}
    for role in ("pastor", "events", "homeroom"):
        clients[role] = world.client(role, "teacher")
        teacher = clients[role].get("/api/me").json()["id"]
        camp.admin.put(f"/api/teachers/{teacher}", json={"name": role, "admin": False, "roles": [role]})
    clients["tablet"] = world.client("tablet", "tablet")
    lists = ("applications", "meals", "rooms/room", "points", "notices", "settlement.xlsx", "record")
    seen = {role: {client.get(f"{camp.path}/{path}").status_code for path in lists} for role, client in clients.items()}
    assert seen == {"pastor": {200}, "events": {200}, "homeroom": {403}, "tablet": {403}}
    for path in ("signup", "me", "review", "receipts"):  # 모든 선생님
        assert clients["homeroom"].get(f"{camp.path}/{path}").status_code == 200
        assert clients["tablet"].get(f"{camp.path}/{path}").status_code == 403
    assert clients["homeroom"].get(f"{camp.path}/receipts").json()["totals"] is None
    assert clients["pastor"].post(f"{camp.path}/rooms/room/draft", json={"size": 4}).status_code == 403
    assert clients["events"].post(f"{camp.path}/rooms/room/draft", json={"size": 4}).status_code == 200


def test_forgetting_waits_for_the_event_to_end_and_removes_health_answers(world: World) -> None:
    camp = open_camp(world)
    camp.apply(**HEALTH)
    camp.round()
    camp.shift(-60 - 60)  # 마감 100일 뒤, 행사가 끝난 지 88일
    assert camp.admin.get("/api/orders/expired").json() == []
    camp.shift(-5)
    [due] = camp.admin.get("/api/orders/expired").json()
    assert (due["kind"], due["event_id"], due["people"]) == ("event", camp.event, 1)
    assert camp.admin.post(f"/api/orders/offers/{camp.offer}/forget", json={"password": PASSWORD}).status_code == 200
    with world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from personal.event_answers").fetchone() == {"n": 0}


