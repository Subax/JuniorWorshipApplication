"""입금: 휴대폰 전달, 거래 내역 파일, 자동 확인과 사람의 확인."""

import io
import random
import threading
from collections import Counter
from datetime import datetime, timedelta

import pytest
from openpyxl import Workbook

from app import deposits as deposits_module
from app.auth import Teacher
from app.deps import now, today
from app.forms import Refused
from app.sources import KST
from conftest import PASSWORD, World
from order_help import Desk, open_desk


# 통과 기준


def test_a_hundred_mixed_deposits_have_no_wrong_confirmation(world: World) -> None:
    """명세서 4장의 통과 기준. 자동 확인은 정확한 입금에서만 일어나고, 같은 알림 두 번은 한 번만 기록된다."""
    desk = open_desk(world)
    headers, rng = desk.phone(), random.Random(4)
    names = ["가상 노을", "가상 바다", "가상 하늘", "가상 이슬", "가상 새벽", "가상 은하", "모의 노을", "모의 바다"]
    made = []
    for number in range(80):
        if number % 40 == 0:  # 같은 주소의 횟수 제한에 걸리지 않도록 신청 서버를 새로 연다.
            desk.outside = world.guardian()
        made.append((names[number % len(names)], desk.order(names[number % len(names)], 1 + number % 6, 1 + number % 3)))
    desk.round()

    start = now().replace(second=0, microsecond=0)
    sent: list[tuple[str, int, int | None]] = []
    """(입금자명, 금액, 자동 확인되어야 하는 신청)"""

    def put(payer: str, amount: int, right: int | None = None) -> None:
        sent.append((payer, amount, right))

    exact, rest = made[:45], made[45:]
    for _, order in exact:  # 정확. 이름이 같은 다른 아이도 섞여 있다.
        put(order["deposit_name"], order["amount"], order["number"])
    for _, order in rest[:8]:  # 번호만
        put(str(order["number"]), order["amount"])
    for name, order in rest[8:16]:  # 이름만
        put(name.split()[1], order["amount"])
    for _, order in rest[16:23]:  # 금액 다름
        put(order["deposit_name"], order["amount"] + 1000)
    for name, order in rest[23:28]:  # 번호 오타. 다른 아이의 번호를 적음
        put(f"{name.split()[1]}{order['number'] - 1}", order["amount"])
    for _, order in rest[28:32]:  # 이름 오타
        put(f"노울{order['number']}", order["amount"])
    for _, order in exact[:8]:  # 두 번 입금
        put(order["deposit_name"], order["amount"])
    for payer in ("김가상", "가상상회", "이자"):  # 신청 없음
        put(payer, 12_000)
    late = rest[32:35]
    outgoing = 5
    repeated = rng.sample(range(45), 7)
    assert len(sent) + len(late) + outgoing + len(repeated) >= 100

    order_of_arrival = [*range(45), *rng.sample(range(45, len(sent)), len(sent) - 45)]
    for place, index in enumerate(order_of_arrival):
        payer, amount, _ = sent[index]
        at = start + timedelta(seconds=place)
        for _ in range(2 if index in repeated else 1):  # 같은 알림이 두 번 도착
            desk.pay(headers, payer, amount, at)
        if place % 20 == 0:
            desk.round()
    for number in range(outgoing):
        assert desk.alert(headers, f"출금 12,000원 {made[number][1]['deposit_name']}") == "ignored"
    desk.round()
    with world.pool.connection() as conn:  # 마감 뒤 입금
        conn.execute("update offers set closes_on = %s", (today() - timedelta(days=1),))
    for _, order in late:
        desk.pay(headers, order["deposit_name"], order["amount"], start + timedelta(minutes=30))
    desk.round()

    recorded = desk.deposits()
    assert len(recorded) == len(sent) + len(late)
    auto = {(row["payer"], row["amount"], row["number"]) for row in recorded if row["state"] == "auto"}
    right = {(payer, amount, number) for payer, amount, number in sent if number}
    assert auto - right == set()  # 잘못된 자동 확인 0건
    assert auto == right
    assert Counter(row["state"] for row in recorded) == {"auto": 45, "open": len(sent) - 45 + len(late)}


# 후보와 이유


@pytest.mark.parametrize(("payer", "amount", "problem"), [
    ("{number}", 12_000, "이름이 없음"),
    ("노을", 12_000, "신청 번호가 없음"),
    ("노을{number}", 10_000, "금액이 다름 (신청 12,000원)"),
    ("바다{number}", 12_000, "이름이 다름"),
    ("노을9999", 12_000, "신청 번호가 다름"),
    ("이노을{number}", 12_000, "이름이 다름"),
    ("노을이엄마", 12_000, "신청 번호가 없음"),
])
def test_the_reason_is_shown_with_the_candidate(world: World, payer: str, amount: int, problem: str) -> None:
    desk = open_desk(world)
    headers, order = desk.phone(), desk.order()
    desk.round()
    desk.pay(headers, payer.format(number=order["number"]), amount)
    [row] = desk.deposits()
    assert row["state"] == "open"
    assert row["candidates"][0]["number"] == order["number"] and problem in row["candidates"][0]["problems"]


@pytest.mark.parametrize("payer", ["노을{number}", "가상노을{number}", "가상 노을 {number}"])
def test_both_the_given_and_the_full_name_are_fine(world: World, payer: str) -> None:
    desk = open_desk(world)
    headers, order = desk.phone(), desk.order()
    desk.pay(headers, payer.format(number=order["number"]), 12_000)
    assert desk.deposits()[0]["state"] == "auto"
    assert desk.outside.get(f"/api/my-order/{order['receipt']}").json()["state"] == "paid"


def test_a_person_links_dismisses_and_releases(world: World) -> None:
    desk = open_desk(world)
    headers, order, other = desk.phone(), desk.order(), desk.order("가상 바다")
    desk.pay(headers, "노을", 12_000)
    [row] = desk.deposits()
    path = f"/api/orders/deposits/{row['id']}"
    assert desk.admin.post(f"{path}/link", json={"number": order["number"]}).status_code == 200
    assert desk.states()[order["number"]] == "paid"
    [linked] = desk.deposits()
    assert (linked["state"], linked["decided_by"]) == ("person", "admin 선생님")
    assert desk.admin.post(f"{path}/link", json={"number": other["number"]}).status_code == 409
    desk.admin.post(f"{path}/release")
    assert desk.states()[order["number"]] == "waiting"
    desk.round()
    assert desk.deposits()[0]["state"] == "open"
    desk.admin.post(f"{path}/none")
    assert desk.deposits()[0]["state"] == "none"
    assert desk.admin.get("/api/orders/deposits").json() == []
    desk.admin.post(f"{path}/release")
    assert desk.deposits()[0]["state"] == "open"
    assert desk.admin.post(f"{path}/release").status_code == 409


def test_a_released_automatic_match_is_not_made_again(world: World) -> None:
    desk = open_desk(world)
    headers, order = desk.phone(), desk.order()
    desk.pay(headers, order["deposit_name"], 12_000)
    [row] = desk.deposits()
    desk.admin.post(f"/api/orders/deposits/{row['id']}/release")
    desk.round()
    [row] = desk.deposits()
    assert row["state"] == "open" and row["candidates"][0]["number"] == order["number"]


def test_a_second_payment_needs_a_clear_answer(world: World) -> None:
    desk = open_desk(world)
    headers, order = desk.phone(), desk.order()
    desk.pay(headers, order["deposit_name"], 12_000)
    desk.pay(headers, order["deposit_name"], 12_000, now() - timedelta(minutes=5))
    row = next(row for row in desk.deposits() if row["state"] == "open")
    assert "이미 입금된 신청" in row["candidates"][0]["problems"]
    path = f"/api/orders/deposits/{row['id']}/link"
    assert desk.admin.post(path, json={"number": order["number"]}).status_code == 409
    assert desk.admin.post(path, json={"number": order["number"], "again": True}).status_code == 200
    assert desk.show()["orders"][0]["paid_amount"] == 24_000


def test_a_book_paid_in_two_parts_is_confirmed_when_the_sum_is_enough(world: World) -> None:
    desk = open_desk(world)
    headers, order = desk.phone(), desk.order(quantity=2)
    for minutes, amount, left in ((9, 10_000, 14_000), (6, 14_000, 0)):
        desk.pay(headers, "노을", amount, now() - timedelta(minutes=minutes))
        [row] = desk.admin.get("/api/orders/deposits").json()
        assert desk.admin.post(f"/api/orders/deposits/{row['id']}/link", json={"number": order["number"]}).json() == {"left": left}
        shown = desk.show()
        assert shown["summary"]["waiting_amount"] == left and shown["summary"]["paid_orders"] == (left == 0)
        assert desk.admin.get("/api/orders/offers").json()["offers"][0]["paid"] == (left == 0)
    assert desk.states() == {order["number"]: "paid"}
    # 하나를 해제하면 다시 일부 입금이 된다.
    desk.admin.post(f"/api/orders/deposits/{row['id']}/release")
    assert desk.states() == {order["number"]: "waiting"} and desk.show()["orders"][0]["paid_amount"] == 10_000
    assert desk.outside.put(f"/api/my-order/{order['receipt']}", json={"quantity": 1}).status_code == 409


def test_a_cancelled_order_is_not_confirmed(world: World) -> None:
    desk = open_desk(world)
    headers, order = desk.phone(), desk.order()
    desk.outside.delete(f"/api/my-order/{order['receipt']}")
    desk.pay(headers, order["deposit_name"], 12_000)
    [row] = desk.deposits()
    assert "취소된 신청" in row["candidates"][0]["problems"]
    path = f"/api/orders/deposits/{row['id']}/link"
    assert desk.admin.post(path, json={"number": order["number"]}).status_code == 409
    desk.admin.post(f"/api/orders/applications/{order['number']}/restore")
    assert desk.admin.post(path, json={"number": order["number"]}).status_code == 200


def test_two_people_linking_at_once_make_one_link(world: World) -> None:
    desk = open_desk(world)
    headers, first, second = desk.phone(), desk.order(), desk.order("가상 바다")
    desk.pay(headers, "김가상", 12_000)
    [row] = desk.deposits()
    church, me = world.settings.church, Teacher(1, "가상", "admin")
    gate, results = threading.Barrier(2), []

    def work(number: int) -> None:
        with world.pool.connection() as conn:
            gate.wait()
            try:
                deposits_module.link(conn, church, row["id"], number, False, me)
                results.append(number)
            except Refused:
                results.append(None)

    threads = [threading.Thread(target=work, args=(order["number"],)) for order in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(None) == 1
    assert list(desk.states().values()).count("paid") == 1


def test_collecting_from_many_places_at_once_moves_each_thing_once(world: World) -> None:
    desk = open_desk(world)
    headers = desk.phone()
    orders = [desk.order() for _ in range(5)]
    for order in orders:
        desk.pay(headers, order["deposit_name"], 12_000)
    threads = [threading.Thread(target=desk.round) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert [row["state"] for row in desk.deposits()] == ["auto"] * 5


# 휴대폰


def test_the_same_alert_twice_is_one_and_unclear_twins_go_to_a_person(world: World) -> None:
    desk = open_desk(world)
    headers, order = desk.phone(), desk.order()
    at, payer = now(), order["deposit_name"]
    desk.pay(headers, payer, 12_000, at)
    desk.pay(headers, payer, 12_000, at)
    desk.round()
    desk.pay(headers, payer, 12_000, at)
    assert len(desk.deposits()) == 1
    # 같은 분에 같은 이름과 금액이지만 다른 알림이다. 버리지 않고 사람이 확인한다.
    desk.pay(headers, payer, 12_000, at + timedelta(seconds=3))
    assert sorted((row["state"], row["doubt"]) for row in desk.deposits()) == [("auto", False), ("open", True)]


def test_only_time_amount_and_name_are_kept(world: World, caplog: pytest.LogCaptureFixture) -> None:
    desk = open_desk(world)
    headers = desk.phone()
    assert desk.alert(headers, "[가상] 110-222-333444 입금 12,000원 김가상 잔액 7,654,321원") == "recorded"
    assert desk.alert(headers, "입금 취소 5,000원 박가상 110-222-333444") == "unread"
    wrong = desk.outside.post("/api/bank/alerts", json={"text": "입금 7,654,321원 최가상", "received_at": "x"}, headers=headers)
    assert wrong.status_code == 422 and "최가상" not in wrong.text
    desk.round()
    kept = caplog.text
    with world.pool.connection() as conn:
        for row in conn.execute(
            "select format('%I.%I', table_schema, table_name) as name from information_schema.tables where table_schema in ('public', 'personal', 'intake')"
        ).fetchall():
            kept += str(conn.execute(f"select * from {row['name']}").fetchall())
    assert "김가상" in kept
    assert not any(secret in kept for secret in ("7,654,321", "7654321", "333444", "박가상", "최가상"))
    assert any("읽지 못한 입금 알림" in todo["title"] for todo in desk.admin.get("/api/todos").json())


def test_a_phone_is_linked_once_and_can_be_cut_off(world: World) -> None:
    desk = open_desk(world)
    made = desk.admin.post("/api/orders/phones", json={"name": "가상 휴대폰"}).json()
    assert desk.outside.post("/api/bank/link", json={"code": "00000000"}).status_code == 401
    key = desk.outside.post("/api/bank/link", json={"code": made["code"]}).json()["key"]
    assert desk.outside.post("/api/bank/link", json={"code": made["code"]}).status_code == 401
    headers = {"Authorization": f"Bearer {key}"}
    assert desk.outside.post("/api/bank/signal", headers=headers).status_code == 200
    found = desk.admin.get("/api/orders/phones").json()
    assert found["server"] == "https://album.church.test/api/bank"
    assert found["phones"][0]["connected"] and key not in str(found)
    with world.pool.connection() as conn:
        assert key not in str(conn.execute("select * from bank_phones").fetchall())
    # 다시 연결하면 이전 열쇠는 끊긴다.
    again = desk.admin.post(f"/api/orders/phones/{made['id']}/code").json()["code"]
    new = {"Authorization": f"Bearer {desk.outside.post('/api/bank/link', json={'code': again}).json()['key']}"}
    desk.round()
    assert desk.outside.post("/api/bank/signal", headers=headers).status_code == 401
    assert desk.outside.post("/api/bank/signal", headers=new).status_code == 200
    desk.admin.delete(f"/api/orders/phones/{made['id']}")
    assert desk.outside.post("/api/bank/signal", headers=new).status_code == 401
    assert desk.outside.post("/api/bank/signal").status_code == 401
    desk.round()


def test_event_staff_see_the_phone_and_when_it_could_not_read(world: World) -> None:
    desk = open_desk(world)
    headers = desk.phone()
    desk.admin.post("/api/orders/phones", json={"name": "가상 새 휴대폰"})
    for _ in range(2):
        assert desk.alert(headers, "입금 취소 5,000원 박가상 110-222-333444") == "unread"
    staff = world.client("events", "teacher")
    path = f"/api/teachers/{staff.get('/api/me').json()['id']}"
    assert staff.get("/api/orders/phones/status").status_code == 403
    desk.admin.put(path, json={"name": "events", "my_password": PASSWORD, "admin": False, "roles": ["events"]})
    assert staff.get("/api/orders/phones").status_code == 403
    found = staff.get("/api/orders/phones/status")
    linked, new = found.json()["phones"]
    assert (linked["connected"], linked["silent"], linked["unread"]) == (True, False, 2) and linked["unread_at"]
    assert (new["connected"], new["silent"], new["unread"], new["unread_at"]) == (False, False, 0, None)
    assert "박가상" not in found.text and "server" not in found.json()
    with world.pool.connection() as conn:
        conn.execute("update bank_phones set seen_at = now() - interval '27 hours'")
        conn.execute("update bank_unread set received_at = received_at - interval '20 days'")
    [linked, _] = staff.get("/api/orders/phones/status").json()["phones"]
    assert linked["silent"] and linked["unread"] == 0


def test_guessing_codes_is_stopped(world: World) -> None:
    desk = open_desk(world)
    codes = [desk.outside.post("/api/bank/link", json={"code": f"{n:08}"}).status_code for n in range(11)]
    assert codes == [401] * 10 + [429]


def test_a_silent_phone_shows_up_and_disappears(world: World) -> None:
    desk = open_desk(world)
    headers = desk.phone()

    def asked() -> bool:
        desk.round()
        return any("연결 점검" in todo["title"] for todo in desk.admin.get("/api/todos").json())

    assert not asked()
    with world.pool.connection() as conn:
        conn.execute("update bank_phones set seen_at = now() - interval '27 hours'")
    assert asked()
    desk.outside.post("/api/bank/signal", headers=headers)
    assert not asked()


# 거래 내역 파일


def excel(rows: list[list[object]]) -> bytes:
    book = Workbook()
    for row in [["가상은행 거래 내역"], ["조회 기간", "2027년"], [], *rows]:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


HEAD: list[object] = ["거래일시", "적요", "출금액", "입금액", "잔액", "내용"]


def upload(desk: Desk, data: bytes, **form: object) -> dict:
    answer = desk.admin.post("/api/orders/deposits/file", files={"file": ("x", data)}, data=form)
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_a_bank_file_adds_only_what_the_phone_missed(world: World) -> None:
    desk = open_desk(world)
    headers, first, missed = desk.phone(), desk.order(), desk.order("가상 바다")
    at = now()
    desk.pay(headers, first["deposit_name"], 12_000, at)
    stamp = at.strftime("%Y.%m.%d %H:%M:%S")
    data = excel([
        HEAD,
        [stamp, "타행이체", None, "12,000", "1,000,000", first["deposit_name"]],
        [stamp, "타행이체", 0, 12_000, "2,000,000", missed["deposit_name"]],
        [stamp, "카드", "5,000", 0, "1,995,000", "가상서점"],
        ["2020.01.01 10:00:00", "타행이체", None, "12,000", "1", "옛거래"],
        ["날짜아님", "타행이체", None, "12,000", "1", "가상"],
    ])
    seen = upload(desk, data)
    assert seen["counts"] == {"new": 1, "known": 1, "old": 1, "unread": 1} and not seen["applied"]
    assert seen["chosen"] == {"day": 0, "clock": None, "amount": 3, "payer": 5}
    assert next(column for column in seen["columns"] if column["name"] == "잔액")["samples"] == []
    assert len(desk.deposits()) == 1
    upload(desk, data, apply="true")
    assert [row["state"] for row in desk.deposits()] == ["auto", "auto"]
    assert upload(desk, data, apply="true")["counts"]["new"] == 0
    # 파일을 먼저 등록한 입금의 알림이 늦게 도착해도 한 번만 남는다.
    desk.pay(headers, missed["deposit_name"], 12_000, at)
    assert len(desk.deposits()) == 2


def test_two_real_payments_in_a_file_stay_two(world: World) -> None:
    desk = open_desk(world)
    headers = desk.phone()
    at = now()
    desk.pay(headers, "김가상", 12_000, at)
    line: list[object] = [at.strftime("%Y-%m-%d"), "", None, 12_000, 0, "김가상"]
    assert upload(desk, excel([HEAD, line, line]), apply="true")["counts"]["new"] == 1
    assert len(desk.deposits()) == 2


def test_csv_with_separate_time_and_signed_amounts(world: World) -> None:
    desk = open_desk(world)
    order = desk.order()
    at = now()
    text = (
        "거래일자,거래시간,구분,거래금액,거래 후 잔액,내용\n"
        f"{at:%Y%m%d},{at:%H:%M:%S},입금,\"12,000\",1,{order['deposit_name']}\n"
        f"{at:%Y%m%d},{at:%H:%M:%S},출금,\"-5,000\",1,가상서점\n"
        f"{at:%Y%m%d},{at:%H:%M:%S},출금,\"5,000\",1,가상서점\n"
    )
    assert upload(desk, text.encode("cp949"), apply="true")["counts"] == {"new": 1, "known": 0, "old": 0, "unread": 0}
    [row] = desk.deposits()
    assert row["state"] == "auto" and datetime.fromisoformat(row["paid_at"]).astimezone(KST).minute == at.minute


def test_columns_can_be_chosen_by_hand(world: World) -> None:
    desk = open_desk(world)
    data = excel([["거래일시", "적요", "들어온 돈", "이름"], [now().strftime("%Y-%m-%d %H:%M"), "x", 12_000, "김가상"]])
    seen = upload(desk, data)
    assert seen["counts"] is None and seen["chosen"]["amount"] is None
    assert upload(desk, data, day=0, amount=2, payer=3)["rows"][0]["payer"] == "김가상"
    refused = desk.admin.post("/api/orders/deposits/file", files={"file": ("x", b"hello")})
    assert refused.status_code == 422
