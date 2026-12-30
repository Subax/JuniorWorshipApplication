"""QT책 신청: 보호자의 접수, 변경과 취소, 명단과 전달, 보관 기한, 권한."""

import io
from datetime import timedelta

import psycopg
import pytest
from openpyxl import load_workbook

from app.db import open_pool
from app.deps import today
from app.deposits import deposit_name
from app.zones import ORDER_ROLE
from conftest import DATABASE_KEY, DATABASE_URL, PASSWORD, World
from order_help import ACCOUNT, open_desk


def student(world: World, name: str, grade: int) -> int:
    body = {"name": name, "grade": grade, "consent_signed_on": "2026-12-01"}
    return int(world.client().post("/api/students", json=body).json()["id"])


# 신청 받기


def test_an_offer_goes_from_draft_to_open_to_closed(world: World) -> None:
    admin = world.client()
    admin.put("/api/settings/modules", json={"on": ["orders"]})
    body = {"name": "가상 QT책", "price": 12_000, "closes_on": str(today())}
    made = admin.post("/api/orders/offers", json=body).json()
    assert (made["state"], made["share"], made["account_ready"]) == ("draft", None, False)
    path = f"/api/orders/offers/{made['id']}"
    assert "계좌" in admin.post(f"{path}/open").json()["detail"]
    admin.put("/api/settings/orders", json=ACCOUNT)
    opened = admin.post(f"{path}/open").json()
    assert opened["state"] == "open"
    assert opened["share"]["url"] is None  # 외부 주소가 없는 개발 서버
    assert admin.post(f"{path}/close").json()["state"] == "closed"
    assert admin.post(f"{path}/open").json()["state"] == "open"
    assert admin.delete(path).status_code == 409
    # 마감일이 지나면 누르지 않아도 마감된다.
    assert admin.put(path, json={**body, "closes_on": str(today() - timedelta(days=1))}).json()["state"] == "closed"
    [listed] = admin.get("/api/orders/offers").json()["offers"]
    assert (listed["price"], listed["state"]) == (12_000, "closed")
    draft = admin.post("/api/orders/offers", json=body).json()["id"]
    assert admin.delete(f"/api/orders/offers/{draft}").status_code == 200


def test_the_share_text_has_what_kakao_needs(world: World) -> None:
    desk = open_desk(world)
    desk.admin.put("/api/connections/kakao_share", json={"values": {"kakao_js_key": "virtual-js-key-1234"}})
    share = desk.show()["share"]
    assert share["kakao_js_key"] == "virtual-js-key-1234"
    assert share["url"] == f"https://album.church.test/#/order/{desk.token}" and share["url"] in share["text"]
    assert len(share["text"]) <= 200  # 카카오톡 공유 텍스트 템플릿의 한도
    desk.admin.post(f"/api/orders/offers/{desk.offer}/close")
    assert desk.show()["share"] is None


def test_the_module_is_off_until_an_admin_turns_it_on(world: World) -> None:
    desk = open_desk(world)
    desk.admin.put("/api/settings/modules", json={"on": []})
    assert desk.admin.get("/api/orders/offers").status_code == 403
    assert desk.outside.get(f"/api/order-form/{desk.token}").status_code == 404


# 보호자의 신청


@pytest.mark.parametrize(("name", "shown"), [
    ("김노을", "노을27"), ("가상 노을", "노을27"), ("남궁노을", "노을27"), ("김솔", "솔27"), ("김가노을", "가노을27"), ("Emma", "Emma27"),
])
def test_deposit_names(name: str, shown: str) -> None:
    assert deposit_name(name, 27) == shown


def test_a_guardian_applies_and_sees_what_to_pay(world: World) -> None:
    desk = open_desk(world)
    form = desk.outside.get(f"/api/order-form/{desk.token}").json()
    assert (form["name"], form["price"], form["state"], form["grades"]) == ("가상 QT책 1, 2월호", 12_000, "open", [1, 2, 3, 4, 5, 6])
    made = desk.order(quantity=2)
    assert (made["amount"], made["deposit_name"], made["state"]) == (24_000, f"노을{made['number']}", "waiting")
    assert made["account"] == {"bank": "가상은행", "number": "000-00-000000", "holder": "가상교회"}

    # 접수함을 옮기기 전과 후에 같은 상태가 보인다.
    mine = f"/api/my-order/{made['receipt']}"
    before = desk.outside.get(mine).json()
    desk.round()
    assert desk.outside.get(mine).json() == before
    assert "노을" not in str(before) and "0001" not in str(before)
    [row] = desk.show()["orders"]
    assert (row["number"], row["child_name"], row["phone"], row["quantity"]) == (made["number"], "가상 노을", "01000000001", 2)
    with world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from intake.orders").fetchone() == {"n": 0}


def test_sending_the_same_form_twice_makes_one_order(world: World) -> None:
    desk = open_desk(world)
    receipt = desk.outside.get(f"/api/order-form/{desk.token}").json()["receipt"]
    first = desk.send(receipt).json()
    assert desk.send(receipt).json() == first
    desk.round()
    assert desk.send(receipt).json() == first
    desk.admin.post(f"/api/orders/offers/{desk.offer}/close")
    assert desk.send(receipt).json()["number"] == first["number"]
    desk.round()
    assert len(desk.show()["orders"]) == 1


@pytest.mark.parametrize("wrong", [
    {"child_name": ""}, {"child_name": "가" * 21}, {"child_name": "=1+1"}, {"child_name": "노을27"}, {"phone": "02-000-0000"},
    {"quantity": 0}, {"quantity": 21}, {"grade": 7}, {"agreed": False}, {"guardian": False}, {"receipt": "short"},
])
def test_wrong_forms_are_refused_without_repeating_the_input(world: World, wrong: dict[str, object]) -> None:
    desk = open_desk(world)
    receipt = desk.outside.get(f"/api/order-form/{desk.token}").json()["receipt"]
    answer = desk.send(**{"receipt": receipt, **wrong})  # type: ignore[arg-type]
    assert answer.status_code == 422
    assert set(answer.json()) == {"detail"} and isinstance(answer.json()["detail"], str)
    assert "가상 노을" not in answer.text


def test_closed_and_unknown_links(world: World) -> None:
    desk = open_desk(world)
    receipt = desk.outside.get(f"/api/order-form/{desk.token}").json()["receipt"]
    desk.admin.post(f"/api/orders/offers/{desk.offer}/close")
    assert desk.outside.get(f"/api/order-form/{desk.token}").json()["state"] == "closed"
    assert desk.send(receipt).status_code == 409
    draft = desk.admin.post("/api/orders/offers", json={"name": "가상 초안", "price": 1000, "closes_on": str(today())}).json()["id"]
    with world.pool.connection() as conn:
        row = conn.execute("select token from offers where id = %s", (draft,)).fetchone()
    assert row and desk.outside.get(f"/api/order-form/{row['token']}").status_code == 404
    assert desk.outside.get(f"/api/my-order/{receipt}").status_code == 404


def test_repeated_requests_from_one_address_are_stopped(world: World) -> None:
    desk = open_desk(world)
    receipt = desk.outside.get(f"/api/order-form/{desk.token}").json()["receipt"]
    codes = [desk.send(receipt).status_code for _ in range(41)]
    assert codes == [201] * 40 + [429]


def test_changing_and_cancelling_before_payment(world: World) -> None:
    desk = open_desk(world)
    first, second = desk.order(), desk.order("가상 바다")
    desk.round()
    mine = f"/api/my-order/{first['receipt']}"
    changed = desk.outside.put(mine, json={"quantity": 3}).json()
    assert (changed["quantity"], changed["amount"]) == (3, 36_000)
    assert desk.show()["orders"][0]["quantity"] == 3
    # 옮기기 전에 두 번 바꿔도 마지막 값이 남는다.
    desk.outside.put(mine, json={"quantity": 1})
    assert desk.outside.delete(mine).json()["state"] == "cancelled"
    assert desk.outside.get(mine).json()["account"] is None
    assert desk.outside.put(mine, json={"quantity": 2}).status_code == 409
    assert desk.states() == {first["number"]: "cancelled", second["number"]: "waiting"}
    assert desk.show()["summary"]["quantity"] == 1
    desk.admin.post(f"/api/orders/offers/{desk.offer}/close")
    assert desk.outside.delete(f"/api/my-order/{second['receipt']}").status_code == 409


def test_a_cancel_that_crosses_a_payment_goes_to_a_person(world: World) -> None:
    desk = open_desk(world)
    headers, made = desk.phone(), desk.order()
    desk.round()
    desk.pay(headers, made["deposit_name"], 12_000)
    desk.round()
    assert desk.outside.delete(f"/api/my-order/{made['receipt']}").status_code == 409
    # 상태를 읽은 직후에 입금이 확인된 경우
    with world.pool.connection() as conn:
        conn.execute("insert into intake.order_changes (number, quantity) values (%s, 0)", (made["number"],))
    desk.round()
    assert desk.states() == {made["number"]: "paid"}
    assert any("변경이나 취소" in todo["title"] for todo in desk.admin.get("/api/todos").json())


def test_the_price_stays_after_the_first_order(world: World) -> None:
    desk = open_desk(world)
    body = {"name": "가상 QT책", "price": 13_000, "closes_on": str(today())}
    path = f"/api/orders/offers/{desk.offer}"
    assert desk.admin.put(path, json=body).status_code == 200
    desk.order()
    assert desk.admin.put(path, json={**body, "price": 14_000}).status_code == 409
    assert desk.admin.put(path, json={**body, "name": "가상 QT책 새 이름"}).status_code == 200


# 외부 역할의 권한


@pytest.mark.parametrize("table", [
    "intake.orders", "intake.order_changes", "intake.bank_alerts", "intake.bank_links", "personal.order_people", "personal.deposits",
    "orders", "offers", "bank_phones", "letters", "students", "teachers", "church_settings", "connection_keys", "albums", "photos",
])
def test_the_order_role_cannot_read_what_was_received(world: World, table: str) -> None:
    with open_pool(DATABASE_URL, role=ORDER_ROLE, key=DATABASE_KEY) as pool, pool.connection() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"select * from {table}")  # type: ignore[arg-type]


@pytest.mark.parametrize("statement", [
    "delete from intake.orders", "update intake.orders set quantity = 1", "insert into orders (number) values (1)",
    "delete from intake.order_changes", "update offers set price = 1",
])
def test_the_order_role_only_adds(world: World, statement: str) -> None:
    with open_pool(DATABASE_URL, role=ORDER_ROLE, key=DATABASE_KEY) as pool, pool.connection() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)  # type: ignore[arg-type]


def test_what_the_order_role_reads_has_no_names(world: World) -> None:
    desk = open_desk(world)
    headers = desk.phone()
    made = desk.order()
    desk.round()
    desk.pay(headers, made["deposit_name"], 12_000)
    desk.order("가상 바다", phone="01000000002")
    with world.order_pool.connection() as conn:
        seen = "".join(
            str(conn.execute(f"select * from {view}").fetchall())  # type: ignore[arg-type]
            for view in ("offer_states", "order_status", "bank_codes", "bank_keys", "shown_settings")
        )
    assert not any(secret in seen for secret in ("노을", "바다", "00000001", "00000002"))


def test_the_public_server_has_no_teacher_pages_and_the_inside_server_no_forms(world: World) -> None:
    desk = open_desk(world)
    desk.outside.cookies.set("jw_session", desk.admin.cookies["jw_session"])
    for path in ("/api/orders/offers", "/api/orders/deposits", f"/api/orders/offers/{desk.offer}", "/api/orders/letters"):
        assert desk.outside.get(path).status_code == 404
    assert desk.admin.get(f"/api/order-form/{desk.token}").status_code == 404


# 명단과 전달


def test_only_a_single_exact_student_is_suggested(world: World) -> None:
    desk = open_desk(world)
    one = student(world, "가상 하늘", 3)
    for _ in range(2):
        student(world, "가상 바다", 3)
    for name, grade in (("가상하늘", 3), ("가상 하늘", 4), ("가상 바다", 3), ("가상 이슬", 3)):
        desk.order(name, grade)
    assert [row["suggestion"] and row["suggestion"]["id"] for row in desk.show()["orders"]] == [one, None, None, None]
    room = desk.admin.post("/api/classes", json={"name": "1반"})
    if room.status_code == 201:
        with world.pool.connection() as conn:
            conn.execute("update students set class_id = %s where id = %s", (room.json()["id"], one))
    linked = desk.admin.post(f"/api/orders/offers/{desk.offer}/students").json()
    assert [row["student_id"] for row in linked["orders"]] == [one, None, None, None]
    assert {"class_name": "반 미정", "quantity": 3} in linked["summary"]["by_class"]
    number = linked["orders"][0]["number"]
    desk.admin.put(f"/api/orders/applications/{number}/student", json={"student_id": None})
    assert desk.show()["orders"][0]["student_id"] is None


def test_handing_out_and_the_excel_list(world: World) -> None:
    desk = open_desk(world)
    first, gone = desk.order(quantity=2), desk.order("가상 바다")
    desk.round()
    desk.admin.post(f"/api/orders/applications/{gone['number']}/cancel")
    path = f"/api/orders/applications/{first['number']}/handed"
    desk.admin.put(path, json={"handed": True})
    assert desk.show()["summary"]["handed"] == 1
    desk.admin.put(path, json={"handed": False})
    assert desk.show()["orders"][0]["handed_at"] is None
    assert desk.admin.put(f"/api/orders/applications/{gone['number']}/handed", json={"handed": True}).status_code == 409
    answer = desk.admin.get(f"/api/orders/offers/{desk.offer}/handout.xlsx")
    rows = [list(row) for row in load_workbook(io.BytesIO(answer.content)).active.iter_rows(values_only=True)]
    assert rows[2] == [3, "반 미정", "가상 노을", first["number"], 2, 24_000, "입금 전", None]
    assert rows[3][:5] == ["합계", None, None, 1, 2]
    assert "0000" not in str(rows)
    # 인쇄하는 명단은 엑셀과 순서와 내용이 같고, 뽑은 사람이 기록에 남는다.
    [printed] = desk.admin.get(f"/api/orders/offers/{desk.offer}/handout").json()
    assert list(printed.values()) == rows[2][:-1] + [""]
    with world.pool.connection() as conn:
        assert conn.execute("select 1 from audit.access_log where action = '나눠 줄 명단 인쇄'").fetchone()


def test_what_people_wrote_is_never_a_formula_in_excel(world: World) -> None:
    desk = open_desk(world)
    with world.pool.connection() as conn:
        conn.execute("update offers set name = '=HYPERLINK(A1)'")
    answer = desk.admin.get(f"/api/orders/offers/{desk.offer}/handout.xlsx")
    cells = [cell for row in load_workbook(io.BytesIO(answer.content)).active.iter_rows() for cell in row]
    assert "HYPERLINK" in str(cells[0].value) and "f" not in {cell.data_type for cell in cells}


# 보관 기한


def test_personal_details_are_deleted_only_by_an_admin_after_the_period(world: World) -> None:
    desk = open_desk(world)
    headers, made = desk.phone(), desk.order()
    desk.round()
    desk.pay(headers, made["deposit_name"], 12_000)
    desk.round()
    forget = f"/api/orders/offers/{desk.offer}/forget"
    assert desk.admin.post(forget, json={"password": PASSWORD}).status_code == 409
    with world.pool.connection() as conn:
        conn.execute("update offers set closes_on = current_date - 91")
    desk.round()
    assert any("보관 기한" in todo["title"] for todo in desk.admin.get("/api/todos").json())
    assert desk.show()["orders"][0]["child_name"] == "가상 노을"  # 자동으로 지우지 않는다.
    [due] = desk.admin.get("/api/orders/expired").json()
    assert due["people"] == 1
    assert desk.admin.post(forget, json={"password": "wrong"}).status_code == 403
    assert desk.admin.post(forget, json={"password": PASSWORD}).json() == {"people": 1}
    [row] = desk.show()["orders"]
    assert (row["child_name"], row["phone"], row["state"], row["quantity"]) == (None, None, "paid", 1)
    assert desk.deposits()[0]["payer"] == ""
    desk.round()
    assert not any("보관 기한" in todo["title"] for todo in desk.admin.get("/api/todos").json())
    assert desk.admin.get(f"/api/orders/offers/{desk.offer}/handout.xlsx").status_code == 200


# 역할


def test_pastors_look_events_edit_and_others_see_nothing(world: World) -> None:
    desk = open_desk(world)
    made = desk.order()
    desk.round()
    clients = {}
    for role in ("pastor", "events", "homeroom", "broadcast"):
        clients[role] = world.client(role, "teacher")
        teacher = clients[role].get("/api/me").json()["id"]
        desk.admin.put(f"/api/teachers/{teacher}", json={"name": role, "my_password": PASSWORD, "admin": False, "roles": [role]})
    looks = ["/api/orders/offers", f"/api/orders/offers/{desk.offer}", "/api/orders/deposits", "/api/orders/letters"]
    assert {role: {client.get(path).status_code for path in looks} for role, client in clients.items()} == {
        "pastor": {200}, "events": {200}, "homeroom": {403}, "broadcast": {403},
    }
    handed = f"/api/orders/applications/{made['number']}/handed"
    assert {role: client.put(handed, json={"handed": True}).status_code for role, client in clients.items()} == {
        "pastor": 403, "events": 200, "homeroom": 403, "broadcast": 403,
    }
    assert clients["pastor"].post("/api/orders/deposits/1/none").status_code == 403
    assert clients["pastor"].get("/api/orders/offers").json()["can_edit"] is False
    assert clients["events"].get("/api/orders/phones").status_code == 403
    assert clients["events"].post(f"/api/orders/offers/{desk.offer}/forget", json={"password": PASSWORD}).status_code == 403


def test_the_account_does_not_move_with_a_settings_bundle(world: World) -> None:
    desk = open_desk(world)
    exported = desk.admin.get("/api/settings/export")
    assert "000-00-000000" not in exported.text
    bundle = exported.json()
    bundle["settings"]["orders"] = {**ACCOUNT, "number": "999-99-999999", "keep_days": 60}
    desk.admin.post("/api/settings/import", json={"bundle": bundle, "apply": True})
    saved = desk.admin.get("/api/settings").json()["values"]["orders"]
    assert (saved["number"], saved["keep_days"]) == ("000-00-000000", 60)


def test_alert_settings_saved_before_the_new_texts_still_work(world: World) -> None:
    admin = world.client()
    value = admin.get("/api/settings").json()["values"]["alerts"]
    for name in ("order_received", "order_paid"):
        del value["texts"][name]
    admin.put("/api/settings/alerts", json={**value, "sender_phone": "0212345678"})
    now = admin.get("/api/settings").json()["values"]["alerts"]
    assert now["sender_phone"] == "0212345678" and "order_paid" in now["texts"]


def test_the_form_tells_how_long_the_name_is_kept(world: World) -> None:
    desk = open_desk(world)
    desk.admin.put("/api/settings/orders", json={**ACCOUNT, "keep_days": 45})
    assert desk.outside.get(f"/api/order-form/{desk.token}").json()["keep_days"] == 45
    made = desk.order()
    again = desk.outside.get(f"/api/my-order/{made['receipt']}")
    # 다시 열 때는 이름이 없으므로, 화면이 '아이 이름과 번호'로 안내할 수 있게 번호만 준다.
    assert again.json()["number"] == made["number"] and "노을" not in again.text and "deposit_name" not in again.json()
