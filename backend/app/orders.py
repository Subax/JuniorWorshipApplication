"""신청받는 일(offer)과 신청(order). QT책 한 호나 행사 하나가 신청받는 일 한 건이다.

- 신청은 외부 접수함(app/intake.py)으로만 들어온다. 번호는 접수 순간에 정해지며 모든 신청에서 하나뿐이다.
- 상태는 저장하지 않고 계산한다. 신청받는 일: draft, open, closed. 신청: waiting, paid, cancelled.
  행사에는 received(입금이 필요 없는 행사의 참가 확정), queued(대기), offered(자리 안내 후 수락 전)가 더 있다.
- 이름과 연락처는 personal.order_people에만 있다.
"""

import secrets
from collections import Counter
from collections.abc import Collection, Iterable
from datetime import date, timedelta
from typing import Any, LiteralString

from openpyxl import Workbook

from app import letters, seats
from app.auth import Teacher
from app.config import Church
from app.db import Conn, Row
from app.deps import now, today
from app.forms import Refused
from app.privacy import refuse_names
from app.sheets import finish

CROWD, CROWD_SPAN = 5, timedelta(minutes=10)
"""이 시간 안에 입금 없는 신청이 이만큼 들어오면 몰린 신청으로 표시한다."""
SAME_PHONE = 3
LOCK = 7317
"""접수함을 옮기는 일과 입금 기록, 가격 수정을 차례로 처리한다."""

ORDERS: LiteralString = """
  select o.number, o.offer_id, o.quantity, o.quantity * f.price as amount, o.ordered_at, o.handed_at,
         f.name as offer, f.closes_on, f.closed_at,
         p.child_name, p.grade, p.phone, p.student_id, s.name as student, c.name as class_name,
         f.kind, f.event_id, e.held_on as starts_on, o.cancelled_at, o.meals, o.seat, o.queued_at, o.offered_until, o.undo_until,
         o.short_reason, case when paid.amount >= o.quantity * f.price or (paid.amount is not null and o.short_at is not null) then 'paid'
              when o.cancelled_at is not null then 'cancelled'
              when o.seat <> 'held' then o.seat when f.price = 0 then 'received' else 'waiting' end as state,
         coalesce(paid.amount, 0) as paid_amount, o.cancelled_at is not null as cancelled
  from orders o join offers f on f.id = o.offer_id left join events e on e.id = f.event_id
       left join personal.order_people p on p.number = o.number
       left join students s on s.id = p.student_id left join classes c on c.id = s.class_id
       left join lateral (select sum(d.amount)::int as amount from personal.deposits d where d.order_number = o.number) paid on true
"""


def hold(conn: Conn) -> None:
    conn.execute("select pg_advisory_xact_lock(%s)", (LOCK,))


# 신청받는 일


def offers(conn: Conn) -> list[Row]:
    """QT책의 목록. 행사 신청은 행사 화면에서 본다."""
    return conn.execute(
        """select f.id, f.kind, f.name, f.price, f.closes_on, f.note, f.state,
                  count(o.number)::int as orders, coalesce(sum(o.quantity), 0)::int as quantity,
                  count(o.number) filter (where s.state = 'paid')::int as paid
           from offer_states f left join orders o on o.offer_id = f.id and o.cancelled_at is null
                left join order_status s on s.number = o.number
           where f.kind = 'book' group by f.id, f.kind, f.name, f.price, f.closes_on, f.note, f.state order by f.id desc limit 100"""
    ).fetchall()


def taking(conn: Conn, modules: Collection[str]) -> set[str]:
    """지금 받고 있어 안내를 보낼 신청의 종류. 공지를 끈 행사는 안내를 보내지 않는다."""
    found = {
        row["kind"]
        for row in conn.execute(
            """select distinct s.kind from offer_states s left join events e on e.id = s.event_id
               where s.state = 'open' and (e.id is null or not 'notices' = any(e.off_steps))"""
        )
    }
    return {kind for kind in found if {"book": "orders", "event": "events"}[kind] in modules}


def offer(conn: Conn, offer_id: int) -> Row:
    row = conn.execute("select * from offer_states where id = %s", (offer_id,)).fetchone()
    if row is None:
        raise Refused("신청을 찾을 수 없습니다. 목록을 새로 열어 주세요.")
    return row


def add_offer(
    conn: Conn, name: str, price: int, closes_on: date, note: str, me: Teacher, event_id: int | None = None
) -> int:
    row = conn.execute(
        """insert into offers (kind, name, price, closes_on, note, token, created_by, event_id)
           values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
        ("event" if event_id else "book", name, price, closes_on, note, secrets.token_urlsafe(24), me.id, event_id),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def change_offer(conn: Conn, offer_id: int, name: str, price: int, closes_on: date, note: str) -> None:
    hold(conn)  # 이전 가격으로 안내받는 보호자가 생기지 않도록 접수 중인 신청을 기다린다.
    now = offer(conn, offer_id)
    taken = conn.execute(
        "select 1 from orders where offer_id = %(id)s union all select 1 from intake.orders where offer_id = %(id)s limit 1",
        {"id": offer_id},
    ).fetchone()
    if price != now["price"] and taken:
        raise Refused("이미 신청이 있어 가격을 바꿀 수 없습니다.")
    conn.execute(
        "update offers set name = %s, price = %s, closes_on = %s, note = %s where id = %s", (name, price, closes_on, note, offer_id)
    )


def open_offer(conn: Conn, offer_id: int, church: Church) -> None:
    """초안을 열거나, 마감한 신청을 다시 연다."""
    if offer(conn, offer_id)["closes_on"] < today():
        raise Refused("마감일이 지났습니다. 마감일을 먼저 수정해 주세요.")
    if offer(conn, offer_id)["forgotten_at"]:
        raise Refused("신청자 정보를 삭제한 신청은 다시 열 수 없습니다.")
    if offer(conn, offer_id)["price"] and not church.orders.account_ready:
        raise Refused("입금 계좌가 없습니다. 관리자가 설정의 '신청과 입금 계좌'에서 입력할 수 있습니다.")
    conn.execute("update offers set opened_at = coalesce(opened_at, now()), closed_at = null where id = %s", (offer_id,))


def close_offer(conn: Conn, offer_id: int) -> None:
    if offer(conn, offer_id)["state"] != "open":
        raise Refused("받는 중인 신청만 마감할 수 있습니다.")
    conn.execute("update offers set closed_at = now() where id = %s", (offer_id,))


def remove_draft(conn: Conn, offer_id: int) -> None:
    if offer(conn, offer_id)["state"] != "draft":
        raise Refused("초안만 삭제할 수 있습니다.")
    conn.execute("delete from offers where id = %s", (offer_id,))


# 신청


def orders(conn: Conn, offer_id: int) -> list[Row]:
    """이름과 학년이 같은 학생이 정확히 한 명일 때만 suggestion으로 제안한다."""
    rows = conn.execute(ORDERS + "where o.offer_id = %s order by o.number", (offer_id,)).fetchall()
    known: dict[tuple[str, int], list[Row]] = {}
    for student in conn.execute(
        """select s.id, s.name, %s - s.first_grade_year + 1 as grade, c.name as class_name
           from students s left join classes c on c.id = s.class_id where s.archived_on is null""",
        (today().year,),
    ):
        known.setdefault((_plain(student["name"]), student["grade"]), []).append(student)
    for row in rows:
        same = known.get((_plain(row["child_name"]), row["grade"]), []) if row["child_name"] else []
        row["suggestion"] = same[0] if row["student_id"] is None and len(same) == 1 else None
    _mark(rows)
    return rows


def _mark(rows: list[Row]) -> None:
    """입금이 없는 신청 중 확인할 것의 표시(signs). 장난 신청인지는 사람이 판단하며, 앱이 취소하지 않는다.

    late: 입금 기한이 지남, together: 짧은 시간에 몰림, same_phone: 같은 번호로 여러 건.
    """
    unpaid = [row for row in rows if row["state"] not in ("paid", "cancelled") and row["paid_amount"] == 0]
    times = sorted(row["ordered_at"] for row in unpaid)
    phones = Counter(row["phone"] for row in unpaid if row["phone"])
    crowded = [(first, last) for first, last in zip(times, times[CROWD - 1 :], strict=False) if last - first <= CROWD_SPAN]
    for row in rows:
        row["signs"] = []
    for row in unpaid:
        if row["state"] == "waiting" and row["closes_on"] < today():
            row["signs"].append("late")
        if any(first <= row["ordered_at"] <= last for first, last in crowded):
            row["signs"].append("together")
        if phones[row["phone"]] >= SAME_PHONE:
            row["signs"].append("same_phone")


def summary(rows: list[Row]) -> dict[str, Any]:
    """주문 수량. 취소한 신청은 세지 않는다."""
    live = [row for row in rows if row["state"] != "cancelled"]
    paid = [row for row in live if row["state"] == "paid"]
    grades: Counter[int] = Counter()
    rooms: Counter[str] = Counter()
    for row in live:
        if row["grade"] is not None:
            grades[row["grade"]] += row["quantity"]
        rooms[row["class_name"] or "반 미정"] += row["quantity"]
    return {
        "orders": len(live),
        "quantity": sum(row["quantity"] for row in live),
        "paid_orders": len(paid),
        "paid_quantity": sum(row["quantity"] for row in paid),
        "waiting_amount": sum(row["amount"] - row["paid_amount"] for row in live if row["state"] == "waiting"),
        "handed": sum(row["handed_at"] is not None for row in live),
        "by_grade": [{"grade": grade, "quantity": n} for grade, n in sorted(grades.items())],
        "by_class": [{"class_name": name, "quantity": n} for name, n in sorted(rooms.items())],
    }


def student_ids(conn: Conn, numbers: Iterable[int]) -> list[int]:
    """신청한 아이의 학생 번호. 아직 학생과 연결하지 않은 신청은 빠진다."""
    rows = conn.execute("select student_id from personal.order_people where number = any(%s) and student_id is not null", (list(numbers),))
    return [row["student_id"] for row in rows]


def link_student(conn: Conn, number: int, student_id: int | None) -> None:
    _found(conn, number)
    if student_id is not None and not conn.execute("select 1 from students where id = %s", (student_id,)).fetchone():
        raise Refused("학생을 찾을 수 없습니다.")
    conn.execute("update personal.order_people set student_id = %s where number = %s", (student_id, number))


def accept_suggestions(conn: Conn, offer_id: int) -> int:
    found = [(row["number"], row["suggestion"]["id"]) for row in orders(conn, offer_id) if row["suggestion"]]
    for number, student_id in found:
        link_student(conn, number, student_id)
    return len(found)


def hand_over(conn: Conn, number: int, handed: bool, me: Teacher) -> None:
    if _found(conn, number)["state"] == "cancelled":
        raise Refused("취소된 신청입니다.")
    if handed:
        conn.execute("update orders set handed_at = now(), handed_by = %s where number = %s and handed_at is null", (me.id, number))
    else:
        conn.execute("update orders set handed_at = null, handed_by = null where number = %s", (number,))


def cancel(conn: Conn, number: int, by_staff: bool = False) -> None:
    """선생님이 취소하면 잠시 자리를 비워 두어, 실수로 취소했을 때 원래 자리로 되돌릴 수 있게 한다."""
    if _found(conn, number)["paid_amount"] > 0:
        raise Refused("입금이 연결된 신청입니다. 연결을 먼저 해제해 주세요.")
    conn.execute(
        "update orders set cancelled_at = now(), undo_until = case when %s then now() + %s end where number = %s and cancelled_at is null",
        (by_staff, seats.UNDO, number),
    )
    letters.drop(conn, number)


def cancel_many(conn: Conn, numbers: list[int]) -> list[int]:
    """고른 신청을 한 번에 취소하고 취소한 번호를 돌려준다. 그사이 입금된 신청과 이미 취소된 신청은 그대로 둔다."""
    hold(conn)
    found = conn.execute(ORDERS + "where o.number = any(%s) order by o.number", (numbers,)).fetchall()
    chosen = [row["number"] for row in found if row["paid_amount"] == 0 and not row["cancelled"]]
    for number in chosen:
        cancel(conn, number, by_staff=True)
    return chosen


def restore(conn: Conn, number: int) -> str | None:
    """원래 자리로 돌아가지 못했으면 이유를 돌려준다."""
    hold(conn)
    order = _found(conn, number)
    if order["state"] != "cancelled":
        return None
    note = seats.reseat(conn, order, now())
    conn.execute("update orders set cancelled_at = null, undo_until = null where number = %s", (number,))
    return note


def confirm_short(conn: Conn, number: int, reason: str, me: Teacher) -> Row:
    """금액보다 적게 입금한 신청을 선생님이 이유를 적고 확정한다."""
    hold(conn)
    order = _found(conn, number)
    if order["state"] != "waiting" or order["paid_amount"] == 0:
        raise Refused("일부만 입금된 신청에서만 직접 확정할 수 있습니다.")
    refuse_names(conn, reason)
    conn.execute(
        "update orders set short_reason = %s, short_by = %s, short_at = now() where number = %s", (reason, me.id, number)
    )
    return _found(conn, number)


def undo_short(conn: Conn, number: int) -> None:
    hold(conn)
    if _found(conn, number)["short_reason"] is None:
        raise Refused("직접 확정한 신청이 아닙니다.")
    conn.execute("update orders set short_reason = null, short_by = null, short_at = null where number = %s", (number,))
    if _found(conn, number)["state"] != "paid":
        letters.drop(conn, number, *letters.PAID)


def _found(conn: Conn, number: int) -> Row:
    # 같은 신청에 입금을 연결하는 일과 겹치지 않도록 먼저 잠근다.
    conn.execute("select 1 from orders where number = %s for update", (number,))
    row = conn.execute(ORDERS + "where o.number = %s", (number,)).fetchone()
    if row is None:
        raise Refused("신청을 찾을 수 없습니다.")
    return row


def handout_rows(rows: list[Row]) -> list[dict[str, Any]]:
    """학년과 반별로 나눠 줄 명단. 엑셀과 인쇄가 함께 쓰며, 연락처는 넣지 않는다."""
    live = [row for row in rows if row["state"] != "cancelled"]
    return [
        {
            "grade": row["grade"], "class_name": row["class_name"] or "반 미정", "child_name": row["child_name"] or "삭제됨",
            "number": row["number"], "quantity": row["quantity"], "amount": row["amount"],
            "paid": "확인" if row["state"] == "paid" else "일부 입금" if row["paid_amount"] else "입금 전",
            "handed": "전달" if row["handed_at"] else "",
        }
        for row in sorted(live, key=lambda r: (r["grade"] or 0, r["class_name"] or "힣", r["child_name"] or "", r["number"]))
    ]


def handout(rows: list[Row], title: str) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "나눠 줄 명단"
    sheet.append([title])
    sheet.append(["학년", "반", "이름", "신청 번호", "권수", "금액", "입금", "전달"])
    live = handout_rows(rows)
    for row in live:
        sheet.append(list(row.values()))
    sheet.append(["합계", None, None, len(live), sum(row["quantity"] for row in live), sum(row["amount"] for row in live)])
    for letter, width in zip("ABCDEFGH", (8, 14, 16, 12, 8, 12, 10, 8), strict=True):
        sheet.column_dimensions[letter].width = width
    return finish(book, (1, 2, sheet.max_row))


# 보관 기한


def expired(conn: Conn, keep_days: int) -> list[Row]:
    """이름과 연락처의 보관 기한이 지난 신청. 지우는 일은 관리자가 확인한 뒤에 한다."""
    return conn.execute(
        """select f.id, f.kind, f.event_id, f.name, f.closes_on, f.last_day + %(keep)s as kept_until, count(p.number)::int as people
           from (select s.*, greatest(s.closes_on, e.held_on, e.ends_on) as last_day
                 from offer_states s left join events e on e.id = s.event_id) f
                left join orders o on o.offer_id = f.id left join personal.order_people p on p.number = o.number
           where f.state = 'closed' and f.forgotten_at is null and f.last_day + %(keep)s < current_date
           group by f.id, f.kind, f.event_id, f.name, f.closes_on, f.last_day order by f.closes_on""",
        {"keep": keep_days},
    ).fetchall()


def forget(conn: Conn, offer_id: int, keep_days: int) -> int:
    """이름, 연락처, 입금자명을 지우고 수량과 금액 기록만 남긴다. 어느 신청도 아닌 그 무렵의 입금도 지운다."""
    hold(conn)
    found = next((row for row in expired(conn, keep_days) if row["id"] == offer_id), None)
    if found is None:
        raise Refused("보관 기한이 지난 신청만 삭제할 수 있습니다.")
    conn.execute("delete from personal.order_people p using orders o where o.number = p.number and o.offer_id = %s", (offer_id,))
    conn.execute("delete from personal.event_answers p using orders o where o.number = p.number and o.offer_id = %s", (offer_id,))
    conn.execute(
        "update personal.deposits d set payer = '' from orders o where o.number = d.order_number and o.offer_id = %s", (offer_id,)
    )
    conn.execute(
        "delete from personal.deposits where order_number is null and paid_at < %s", (today() - timedelta(days=keep_days),)
    )
    conn.execute("update offers set forgotten_at = now() where id = %s", (offer_id,))
    return int(found["people"])


def _plain(name: str) -> str:
    return "".join(name.split())
