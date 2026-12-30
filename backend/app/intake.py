"""외부 접수함. 위쪽은 외부 서버가 넣는 일, 아래쪽은 업무 서버가 옮기고 비우는 일이다.

외부 서버의 역할(zones.ORDER_ROLE)은 접수함에 넣기만 할 수 있고, 이름과 연락처와 입금자명은 읽지 못한다.
"""

import secrets
from datetime import datetime
from typing import Literal

from app import bank_alert, bank_phones, deposits, event_meals, letters, orders, seats, signups, todos
from app.auth import digest
from app.bank_alert import Paid
from app.config import Church
from app.db import Conn, Row
from app.deps import now
from app.forms import Refused
from app.sources import KST

# 외부 서버


def offer(conn: Conn, token: str) -> Row | None:
    return conn.execute("select * from offer_states where token = %s and state <> 'draft'", (token,)).fetchone()


def status(conn: Conn, receipt: str) -> Row | None:
    """본인 신청의 상태. 이름과 연락처는 들어 있지 않다."""
    return conn.execute(
        """select s.number, s.quantity, s.quantity * f.price as amount, s.state, f.kind, f.name as offer, f.price, f.closes_on,
                  s.state in ('queued', 'offered') or (s.state in ('waiting', 'received') and f.state = 'open' and not s.partly_paid)
                    as can_change, s.partly_paid
           from order_status s join offer_states f on f.id = s.offer_id where s.receipt_hash = %s""",
        (digest(receipt),),
    ).fetchone()


def event_status(conn: Conn, receipt: str, at: datetime) -> Row | None:
    """행사 신청의 일정, 고른 끼니, 대기 번호. QT책 신청이면 None."""
    row = conn.execute(
        """select e.*, s.meals as chosen, s.offered_until, f.state as offer_state, s.state,
                  case when s.state = 'queued' then (
                    select count(*)::int from order_status w where w.offer_id = s.offer_id and w.state = 'queued'
                      and (w.queued_at, w.number) <= (s.queued_at, s.number)) end as waiting_number
           from order_status s join shown_events e using (offer_id) join offer_states f on f.id = s.offer_id
           where s.receipt_hash = %s""",
        (digest(receipt),),
    ).fetchone()
    if row is None:
        return None
    meals = signups.meals(conn, row["event_id"])
    return {
        **{name: row[name] for name in ("starts_on", "ends_on", "place", "gathering", "supplies", "waiting_number", "meals_lock_at")},
        "answer_by": row["offered_until"] if row["state"] == "offered" else None,
        "meals": [{**meal, "chosen": meal["id"] in row["chosen"]} for meal in meals],
        "can_change_meals": bool(meals) and row["state"] != "cancelled" and row["offer_state"] == "open"
        and (row["meals_lock_at"] is None or at < row["meals_lock_at"]),
    }


def account(conn: Conn) -> Row | None:
    return conn.execute("select bank, number, holder from shown_account").fetchone()


def keep_days(conn: Conn, church: Church) -> int:
    """신청자의 이름과 연락처를 마감 뒤 보관하는 기간. 동의 문구에 쓴다."""
    row = conn.execute("select keep_days from shown_account").fetchone()
    return (row and row["keep_days"]) or church.orders.keep_days


def count_request(conn: Conn, who: bytes, limit: int, minutes: int) -> bool:
    """횟수를 남기고 요청해도 되는지 알려 준다. 요청이 거절되거나 서버를 다시 시작해도 횟수는 남는다."""
    row = conn.execute("select intake.count_request(%s, %s, %s) as allowed", (who, limit, minutes)).fetchone()
    conn.commit()
    assert row is not None
    return bool(row["allowed"])


def submit(
    conn: Conn, found: Row, receipt: str, child_name: str, grade: int, phone: str, quantity: int, answers: signups.Answers | None = None
) -> Row:
    """같은 receipt로 다시 보내면 처음 접수한 신청을 그대로 돌려준다. 정원이 찬 행사이면 대기로 접수한다."""
    orders.hold(conn)
    known = status(conn, receipt)
    if known is None:
        if found["state"] != "open":
            raise Refused("신청이 마감되었습니다. 담당 선생님께 문의해 주세요.")
        allowed = conn.execute("select intake.may_order(%s, %s) as more", (found["id"], phone)).fetchone()
        if not (allowed and allowed["more"]):
            raise Refused("이 번호로 할 수 있는 신청은 여섯 건까지입니다. 더 필요하시면 담당 선생님께 연락해 주세요.")
        conn.execute(
            """insert into intake.orders (receipt_hash, offer_id, child_name, grade, phone, quantity, seat, meals, gender, bus,
                 allergies, medicine, health_agreed)
               values (%(receipt)s, %(offer)s, %(child_name)s, %(grade)s, %(phone)s, %(quantity)s, %(seat)s, %(meals)s, %(gender)s, %(bus)s,
                 %(allergies)s, %(medicine)s, %(health_agreed)s)""",
            {
                "receipt": digest(receipt), "offer": found["id"], "child_name": child_name, "grade": grade, "phone": phone,
                "quantity": quantity, "seat": "held" if seats.has_room(conn, found["id"]) else "queued",
                **(answers or signups.Answers()).model_dump(),
            },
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
    if not now["can_change"] or (quantity and now["kind"] == "event"):
        raise Refused("입금이 확인되었거나 마감된 신청은 바꿀 수 없습니다. 담당 선생님께 문의해 주세요.")
    conn.execute("insert into intake.order_changes (number, quantity) values (%s, %s)", (now["number"], quantity))
    return status(conn, receipt)


def accept(conn: Conn, receipt: str, at: datetime) -> Row | None:
    """대기하던 가정이 안내받은 자리를 수락한다."""
    orders.hold(conn)
    mine, event = status(conn, receipt), event_status(conn, receipt, at)
    if mine is None or event is None:
        return None
    if mine["state"] != "offered" or at > event["answer_by"]:
        raise Refused("수락할 수 있는 자리가 없습니다. 담당 선생님께 문의해 주세요.")
    conn.execute("insert into intake.order_changes (number, accept) values (%s, true)", (mine["number"],))
    return status(conn, receipt)


def change_meals(conn: Conn, receipt: str, wanted: list[int], at: datetime) -> Row | None:
    orders.hold(conn)
    mine, event = status(conn, receipt), event_status(conn, receipt, at)
    if mine is None or event is None:
        return None
    if not event["can_change_meals"]:
        raise Refused("끼니를 바꿀 수 있는 기간이 지났습니다. 담당 선생님께 문의해 주세요.")
    if not set(wanted) <= {meal["id"] for meal in event["meals"]}:
        raise Refused("끼니를 다시 선택해 주세요.")
    conn.execute("insert into intake.order_changes (number, meals) values (%s, %s)", (mine["number"], sorted(set(wanted))))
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


def forget_requests(conn: Conn) -> None:
    """요청 횟수의 기록은 하루만 둔다."""
    conn.execute("delete from intake.request_counts where at < now() - interval '1 day'")


def collect(conn: Conn, church: Church) -> None:
    """접수함의 내용을 옮기고 비운다. 여러 곳에서 동시에 불러도 한 번만 옮긴다."""
    orders.hold(conn)
    event_meals.freeze(conn, now())
    for row in conn.execute("delete from intake.bank_links returning *").fetchall():
        conn.execute(
            """update bank_phones set key_hash = %(key_hash)s, linked_at = %(received_at)s, seen_at = %(received_at)s,
                 code_hash = null, code_expires_at = null where code_hash = %(code_hash)s""",
            row,
        )
    for row in _emptied(conn, "orders", "number"):
        conn.execute(
            """insert into orders (number, offer_id, receipt_hash, quantity, ordered_at, seat, queued_at, meals)
               values (%(number)s, %(offer_id)s, %(receipt_hash)s, %(quantity)s, %(received_at)s, %(seat)s,
                       case when %(seat)s = 'queued' then %(received_at)s::timestamptz end, %(meals)s)""",
            row,
        )
        conn.execute(
            """insert into personal.order_people (number, child_name, grade, phone)
               values (%(number)s, %(child_name)s, %(grade)s, %(phone)s)""",
            row,
        )
        order = _order(conn, row["number"])
        if order["kind"] == "event":
            signups.keep_answers(conn, row)
        else:
            letters.received(conn, order, church)
    for row in _emptied(conn, "order_changes", "id"):
        _apply_change(conn, church, row)
    for row in _emptied(conn, "bank_alerts", "id"):
        conn.execute(
            "update bank_phones set seen_at = greatest(seen_at, %s) where id = %s", (row["received_at"], row["phone_id"])
        )
        if row["kind"] == "deposit":
            deposits.record_alert(conn, church, row["alert_key"], row["paid_at"], row["amount"], row["payer"])
        elif row["kind"] == "unread":
            bank_phones.count_unread(conn, row["phone_id"], row["received_at"])
            day = row["received_at"].astimezone(KST)
            title = f"{day.month}월 {day.day}일에 읽지 못한 입금 알림이 있습니다. 은행 앱과 비교해 주세요"
            todos.add(conn, f"bank-unread:{day.date()}", "입금", title, "#/orders/deposits", receiver(conn))
    if "events" in church.modules:
        seats.move_up(conn, now())


def _emptied(conn: Conn, table: Literal["orders", "order_changes", "bank_alerts"], key: Literal["number", "id"]) -> list[Row]:
    return sorted(conn.execute(f"delete from intake.{table} returning *").fetchall(), key=lambda row: int(row[key]))


def _order(conn: Conn, number: int) -> Row:
    row = conn.execute(orders.ORDERS + "where o.number = %s", (number,)).fetchone()
    assert row is not None
    return row


def _apply_change(conn: Conn, church: Church, change: Row) -> None:
    order = _order(conn, change["number"])
    if change["accept"]:
        seats.accept(conn, order["number"], change["received_at"])
    elif change["meals"] is not None:
        conn.execute("update orders set meals = %s where number = %s", (change["meals"], order["number"]))
    elif order["paid_amount"] > 0:
        # 보호자가 바꾸는 사이에 입금이 먼저 확인되었다.
        title = f"입금된 신청 {order['number']}번의 보호자가 변경이나 취소를 요청했습니다"
        href = f"#/events/{order['event_id']}/applications" if order["kind"] == "event" else f"#/orders/{order['offer_id']}"
        todos.add(conn, f"order-change:{change['id']}", "신청", title, href, receiver(conn))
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
