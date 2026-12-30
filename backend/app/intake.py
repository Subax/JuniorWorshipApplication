"""외부 접수함. 위쪽은 외부 서버가 넣는 일, 아래쪽은 업무 서버가 옮기고 비우는 일이다.

외부 서버의 역할(zones.ORDER_ROLE)은 접수함에 넣기만 할 수 있고, 이름과 연락처와 입금자명은 읽지 못한다.
"""

import secrets
from datetime import datetime
from typing import Literal

from app import bank_alert, deposits, letters, orders, todos
from app.auth import digest
from app.bank_alert import Paid
from app.config import Church
from app.db import Conn, Row
from app.forms import Refused
from app.sources import KST

# 외부 서버


def offer(conn: Conn, token: str) -> Row | None:
    return conn.execute("select * from offer_states where token = %s and state <> 'draft'", (token,)).fetchone()


def status(conn: Conn, receipt: str) -> Row | None:
    """본인 신청의 상태. 이름과 연락처는 들어 있지 않다."""
    return conn.execute(
        """select s.number, s.quantity, s.quantity * f.price as amount, s.state, f.name as offer, f.price, f.closes_on,
                  s.state = 'waiting' and f.state = 'open' as can_change
           from order_status s join offer_states f on f.id = s.offer_id where s.receipt_hash = %s""",
        (digest(receipt),),
    ).fetchone()


def account(conn: Conn) -> Row | None:
    return conn.execute("select bank, number, holder from shown_account").fetchone()


def submit(conn: Conn, found: Row, receipt: str, child_name: str, grade: int, phone: str, quantity: int) -> Row:
    """같은 receipt로 다시 보내면 처음 접수한 신청을 그대로 돌려준다."""
    orders.hold(conn)
    known = status(conn, receipt)
    if known is None:
        if found["state"] != "open":
            raise Refused("신청이 마감되었습니다. 담당 선생님께 문의해 주세요.")
        conn.execute(
            """insert into intake.orders (receipt_hash, offer_id, child_name, grade, phone, quantity)
               values (%s, %s, %s, %s, %s, %s)""",
            (digest(receipt), found["id"], child_name, grade, phone, quantity),
        )
        known = status(conn, receipt)
    assert known is not None
    return known


def change(conn: Conn, receipt: str, quantity: int) -> Row | None:
    """quantity가 0이면 취소."""
    orders.hold(conn)
    now = status(conn, receipt)
    if now is None:
        return None
    if not now["can_change"]:
        raise Refused("입금이 확인되었거나 마감된 신청은 바꿀 수 없습니다. 담당 선생님께 문의해 주세요.")
    conn.execute("insert into intake.order_changes (number, quantity) values (%s, %s)", (now["number"], quantity))
    return status(conn, receipt)


def link_phone(conn: Conn, code: str) -> str | None:
    """맞는 코드이면 열쇠를 돌려준다. 열쇠는 이때 한 번만 보인다."""
    orders.hold(conn)
    if conn.execute("select 1 from bank_codes where code_hash = %s", (digest(code),)).fetchone() is None:
        return None
    key = secrets.token_urlsafe(32)
    conn.execute("insert into intake.bank_links (code_hash, key_hash) values (%s, %s)", (digest(code), digest(key)))
    return key


def phone(conn: Conn, key: str) -> int | None:
    row = conn.execute("select phone_id from bank_keys where key_hash = %s", (digest(key),)).fetchone()
    return row["phone_id"] if row else None


def signal(conn: Conn, phone_id: int) -> None:
    conn.execute("insert into intake.bank_alerts (phone_id, kind) values (%s, 'signal')", (phone_id,))


def bank_alert_arrived(
    conn: Conn, phone_id: int, text: str, received_at: datetime, alert_id: str | None
) -> Literal["recorded", "ignored", "unread"]:
    """원문은 여기에서 읽고 버린다."""
    read = bank_alert.read(text, received_at)
    if isinstance(read, Paid):
        conn.execute(
            """insert into intake.bank_alerts (phone_id, kind, alert_key, paid_at, amount, payer)
               values (%s, 'deposit', %s, %s, %s, %s)""",
            (phone_id, deposits.alert_key(phone_id, alert_id, received_at, read), read.paid_at, read.amount, read.payer),
        )
        return "recorded"
    if read == "ignored":
        signal(conn, phone_id)
        return "ignored"
    conn.execute("insert into intake.bank_alerts (phone_id, kind) values (%s, 'unread')", (phone_id,))
    return "unread"


# 업무 서버


def collect(conn: Conn, church: Church) -> None:
    """접수함의 내용을 옮기고 비운다. 여러 곳에서 동시에 불러도 한 번만 옮긴다."""
    orders.hold(conn)
    for row in conn.execute("delete from intake.bank_links returning *").fetchall():
        conn.execute(
            """update bank_phones set key_hash = %(key_hash)s, linked_at = %(received_at)s, seen_at = %(received_at)s,
                 code_hash = null, code_expires_at = null where code_hash = %(code_hash)s""",
            row,
        )
    for row in _emptied(conn, "orders", "number"):
        conn.execute(
            """insert into orders (number, offer_id, receipt_hash, quantity, ordered_at)
               values (%(number)s, %(offer_id)s, %(receipt_hash)s, %(quantity)s, %(received_at)s)""",
            row,
        )
        conn.execute(
            """insert into personal.order_people (number, child_name, grade, phone)
               values (%(number)s, %(child_name)s, %(grade)s, %(phone)s)""",
            row,
        )
        letters.received(conn, _order(conn, row["number"]), church)
    for row in _emptied(conn, "order_changes", "id"):
        _apply_change(conn, church, row)
    for row in _emptied(conn, "bank_alerts", "id"):
        conn.execute(
            "update bank_phones set seen_at = greatest(seen_at, %s) where id = %s", (row["received_at"], row["phone_id"])
        )
        if row["kind"] == "deposit":
            deposits.record_alert(conn, church, row["alert_key"], row["paid_at"], row["amount"], row["payer"])
        elif row["kind"] == "unread":
            day = row["received_at"].astimezone(KST)
            title = f"{day.month}월 {day.day}일에 읽지 못한 입금 알림이 있습니다. 은행 앱과 비교해 주세요"
            todos.add(conn, f"bank-unread:{day.date()}", "입금", title, "#/orders/deposits", receiver(conn))


def _emptied(conn: Conn, table: Literal["orders", "order_changes", "bank_alerts"], key: Literal["number", "id"]) -> list[Row]:
    return sorted(conn.execute(f"delete from intake.{table} returning *").fetchall(), key=lambda row: int(row[key]))


def _order(conn: Conn, number: int) -> Row:
    row = conn.execute(orders.ORDERS + "where o.number = %s", (number,)).fetchone()
    assert row is not None
    return row


def _apply_change(conn: Conn, church: Church, change: Row) -> None:
    order = _order(conn, change["number"])
    if order["state"] == "paid":
        # 보호자가 바꾸는 사이에 입금이 먼저 확인되었다.
        title = f"입금된 신청 {order['number']}번의 보호자가 변경이나 취소를 요청했습니다"
        todos.add(conn, f"order-change:{change['id']}", "신청", title, f"#/orders/{order['offer_id']}", receiver(conn))
    elif order["state"] == "cancelled":
        return
    elif change["quantity"] == 0:
        orders.cancel(conn, order["number"])
    elif change["quantity"] != order["quantity"]:
        conn.execute("update orders set quantity = %s where number = %s", (change["quantity"], order["number"]))
        letters.received(conn, _order(conn, order["number"]), church, again=f":{change['id']}")


def receiver(conn: Conn) -> todos.Receiver:
    """신청과 입금의 할 일을 받을 사람. 행사 담당이 없는 교회에서는 관리자가 받는다."""
    found = conn.execute(
        "select 1 from teacher_roles r join teachers t on t.id = r.teacher_id where r.role = 'events' and t.active limit 1"
    ).fetchone()
    return "events" if found else "admin"
