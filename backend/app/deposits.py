"""입금의 기록과 판정.

- 자동 확인은 기록하는 순간에 한 번만 한다. 신청 번호, 이름, 금액이 모두 맞고 걸리는 점이 하나도 없을 때만이다.
- 연결한 입금의 합계가 금액보다 적으면 '일부 입금'이며 확정하지 않는다. 확정은 선생님이 이유를 적고 직접 한다.
- 나머지는 후보와 이유를 보여 주고 선생님이 고른다. 송금과 환불 기능은 없다.
- 상태: open(확인할 입금), auto(자동 확인), person(사람 확인), none(신청 없음). 저장하지 않고 계산한다.
"""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from app import letters
from app.auth import Teacher
from app.bank_alert import Paid
from app.bank_file import Line
from app.config import Church
from app.db import Conn, Row
from app.deps import today
from app.forms import Refused
from app.orders import ORDERS, confirm_short, hold
from app.sources import KST

NEAR = timedelta(minutes=10)
"""알림과 거래 내역 파일의 시각 차이. 이 안의 같은 이름, 같은 금액은 같은 입금일 수 있다."""
WAITING_SEAT = ("queued", "offered")
DOUBLE_SURNAMES = ("남궁", "황보", "제갈", "사공", "선우", "서문", "독고", "동방")
STATE = """case when order_number is not null then case when decided_by is null then 'auto' else 'person' end
                when decided_by is not null then 'none' else 'open' end"""


def given_name(name: str) -> str:
    """성을 뺀 이름. 띄어 쓴 이름은 마지막 낱말이다."""
    words = name.split()
    if len(words) > 1:
        return words[-1]
    if not re.fullmatch(r"[가-힣]{2,4}", name):
        return name
    return name[2:] if len(name) > 2 and name.startswith(DOUBLE_SURNAMES) else name[1:]


def deposit_name(child_name: str, number: int) -> str:
    """보호자에게 안내하는 입금자명. 예: 노을27"""
    return f"{given_name(child_name)}{number}"


def _split(payer: str) -> tuple[str, int | None]:
    found = re.fullmatch(r"(.*?)(\d{1,9})?", "".join(payer.split()))
    assert found is not None
    return found[1], int(found[2]) if found[2] else None


@dataclass(frozen=True)
class _Match:
    number: bool
    name: bool
    similar: bool
    problems: list[str]
    """자동으로 확인할 수 없는 이유."""


def _match(order: Row, deposit: Row) -> _Match:
    name, number = _split(deposit["payer"])
    child = order["child_name"] or ""
    names = {"".join(child.split()), given_name(child)} - {""}
    same_number, same_name = number == order["number"], name in names
    similar = any(len(each) > 1 and each in name for each in names)
    problems = []
    if number is None:
        problems.append("신청 번호가 없음")
    elif not same_number:
        problems.append("신청 번호가 다름")
    if not name:
        # 번호만 적은 입금은 번호를 잘못 적었는지 알 수 없다.
        problems.append("이름이 없음")
    elif not same_name:
        problems.append("이름이 다름")
    left = order["amount"] - order["paid_amount"]
    if order["state"] == "waiting" and left < order["amount"]:
        problems.append(f"일부 입금된 신청 (남은 금액 {left:,}원)")
    elif deposit["amount"] != order["amount"]:
        problems.append(f"금액이 다름 (신청 {order['amount']:,}원)")
    if order["state"] == "paid":
        problems.append("이미 입금된 신청")
    if order["cancelled"]:
        problems.append("취소된 신청")
    if _late(order, deposit):
        problems.append("마감 뒤 입금")
    if _too_early(order, deposit):
        problems.append("신청보다 먼저 들어온 입금")
    return _Match(same_number, same_name, similar, problems)


def _day(at: datetime) -> date:
    return at.astimezone(KST).date()


def _late(order: Row, deposit: Row) -> bool:
    closed = order["closed_at"]
    if closed and (deposit["paid_at"] > closed if deposit["has_time"] else _day(deposit["paid_at"]) > _day(closed)):
        return True
    return bool(_day(deposit["paid_at"]) > order["closes_on"])


def _too_early(order: Row, deposit: Row) -> bool:
    if deposit["has_time"]:
        return bool(deposit["paid_at"] < order["ordered_at"] - NEAR)
    return _day(deposit["paid_at"]) < _day(order["ordered_at"])


# 기록


def alert_key(phone_id: int, alert_id: str | None, received_at: datetime, paid: Paid) -> bytes:
    """같은 알림을 두 번 받았는지 확인하는 값. 읽어 낸 내용만 쓰고 원문은 넣지 않는다."""
    parts = (phone_id, alert_id or "", received_at.timestamp(), paid.paid_at.timestamp(), paid.amount, paid.payer)
    return hashlib.sha256(repr(parts).encode()).digest()


def record_alert(conn: Conn, church: Church, key: bytes, paid_at: datetime, amount: int, payer: str) -> None:
    """hold()를 먼저 호출한다. 이미 기록한 알림이면 아무 일도 하지 않는다."""
    if conn.execute("select 1 from personal.deposits where alert_key = %s", (key,)).fetchone():
        return
    near = conn.execute(
        """select id, alert_key from personal.deposits
           where amount = %(amount)s and payer = %(payer)s
             and case when has_time then paid_at between %(at)s - %(near)s and %(at)s + %(near)s
                      else (paid_at at time zone 'Asia/Seoul')::date = (%(at)s at time zone 'Asia/Seoul')::date end
           order by id""",
        {"amount": amount, "payer": payer, "at": paid_at, "near": NEAR},
    ).fetchall()
    from_file = next((row for row in near if row["alert_key"] is None), None)
    if from_file:
        conn.execute("update personal.deposits set alert_key = %s where id = %s", (key, from_file["id"]))
        return
    _insert(conn, church, paid_at, True, amount, payer, key, doubt=bool(near))


def merge_lines(conn: Conn, church: Church, lines: Sequence[Line], apply: bool) -> dict[str, int]:
    """거래 내역 파일의 입금을 이미 기록한 입금과 한 건씩 짝짓고, 짝이 없는 것만 새로 기록한다."""
    hold(conn)
    since = conn.execute("select min(opened_at) as at from offers where opened_at is not null and forgotten_at is null").fetchone()
    if since is None or since["at"] is None:
        raise Refused("받는 중이거나 확인할 신청이 없습니다. 신청을 먼저 열어 주세요.")
    # 보관 기한이 지나 지운 입금이 파일로 다시 들어오지 않게 한다.
    first_day = max(_day(since["at"]), today() - timedelta(days=church.orders.keep_days))
    fresh = [line for line in lines if line.paid_at.date() >= first_day]
    known = conn.execute("select id, paid_at, has_time, amount, payer from personal.deposits").fetchall()
    pairs = sorted(
        (gap, index, row["id"])
        for index, line in enumerate(fresh)
        for row in known
        if row["amount"] == line.amount and _same_payer(row["payer"], line.payer) and (gap := _gap(row, line)) is not None
    )
    used_lines: set[int] = set()
    used_rows: set[int] = set()
    for _, index, row_id in pairs:
        if index not in used_lines and row_id not in used_rows:
            used_lines.add(index)
            used_rows.add(row_id)
    new = [line for index, line in enumerate(fresh) if index not in used_lines]
    if apply:
        for line in sorted(new, key=lambda line: line.paid_at):
            _insert(conn, church, line.paid_at, line.has_time, line.amount, line.payer, None, doubt=False)
    return {"new": len(new), "known": len(used_lines), "old": len(lines) - len(fresh)}


def _same_payer(a: str, b: str) -> bool:
    return "".join(a.split()) == "".join(b.split())


def _gap(row: Row, line: Line) -> timedelta | None:
    if not (row["has_time"] and line.has_time):
        return timedelta() if _day(row["paid_at"]) == line.paid_at.date() else None
    gap = abs(row["paid_at"] - line.paid_at)
    return gap if gap <= NEAR else None


def _insert(
    conn: Conn, church: Church, paid_at: datetime, has_time: bool, amount: int, payer: str, key: bytes | None, doubt: bool
) -> None:
    deposit = conn.execute(
        """insert into personal.deposits (paid_at, has_time, amount, payer, alert_key, doubt) values (%s, %s, %s, %s, %s, %s)
           returning id, paid_at, has_time, amount, payer""",
        (paid_at, has_time, amount, payer, key, doubt),
    ).fetchone()
    assert deposit is not None
    _, number = _split(payer)
    if doubt or number is None:
        return
    order = _lock_order(conn, number)
    if order and order["state"] not in WAITING_SEAT and not _match(order, deposit).problems:
        conn.execute("update personal.deposits set order_number = %s, decided_at = now() where id = %s", (number, deposit["id"]))
        _tell(conn, order, church)


def _tell(conn: Conn, order: Row, church: Church) -> None:
    """행사의 참가 확정 안내는 승인한 문구로 따로 보낸다(app/event_notices.py)."""
    if order["kind"] == "book":
        letters.paid(conn, order, church)


def _lock_order(conn: Conn, number: int) -> Row | None:
    conn.execute("select 1 from orders where number = %s for update", (number,))
    return conn.execute(ORDERS + "where o.number = %s", (number,)).fetchone()


# 선생님의 확인


def listed(conn: Conn, everything: bool) -> list[dict[str, Any]]:
    """확인할 입금마다 후보와 이유를 붙인다."""
    rows = conn.execute(
        f"""select id, paid_at, has_time, amount, payer, doubt, order_number as number, {STATE} as state, decided_at,
                   (select name from teachers t where t.id = decided_by) as decided_by
            from personal.deposits where %s or (order_number is null and decided_by is null)
            order by (order_number is null and decided_by is null) desc, paid_at desc, id desc limit 500""",
        (everything,),
    ).fetchall()
    found = conn.execute(ORDERS + "where f.forgotten_at is null order by o.number").fetchall()
    by_number = {order["number"]: order for order in found}
    return [
        {
            **row,
            "order": _brief(by_number[row["number"]]) if row["number"] in by_number else None,
            "candidates": _candidates(found, row) if row["state"] == "open" else [],
        }
        for row in rows
    ]


def _brief(order: Row) -> dict[str, Any]:
    return {name: order[name] for name in ("number", "offer", "child_name", "grade", "quantity", "amount", "paid_amount", "state")}


def _candidates(orders: list[Row], deposit: Row) -> list[dict[str, Any]]:
    found = []
    for order in orders:
        if order["state"] in WAITING_SEAT:
            continue  # 자리가 정해지기 전에는 연결할 수 없다.
        match = _match(order, deposit)
        if match.number or match.name or match.similar:
            problems = match.problems or ["이미 해제했거나 다시 확인이 필요한 입금"]
            if deposit["doubt"]:
                problems = ["같은 알림이 두 번 왔을 수 있음", *match.problems]
            found.append((len(match.problems), not match.number, order["number"], {**_brief(order), "problems": problems}))
    return [each[3] for each in sorted(found, key=lambda each: each[:3])[:5]]


def link(conn: Conn, church: Church, deposit_id: int, number: int, again: bool, me: Teacher) -> Row:
    """연결한 뒤의 신청을 돌려준다. 합계가 금액보다 적으면 확정하지 않는다(state가 waiting이고 paid_amount가 0보다 크다)."""
    order = _lock_order(conn, number)
    if order is None:
        raise Refused("신청을 찾을 수 없습니다.")
    if order["cancelled"]:
        raise Refused("취소된 신청입니다. 신청을 먼저 복구해 주세요.")
    if order["state"] in WAITING_SEAT:
        raise Refused("대기 중인 신청입니다. 자리가 정해진 뒤에 연결해 주세요.")
    already = order["state"] == "paid"
    if already and not again:
        raise Refused("이미 입금된 신청입니다. 나누어 입금했거나 두 번 입금한 경우에만 다시 연결해 주세요.")
    done = conn.execute(
        """update personal.deposits set order_number = %s, decided_by = %s, decided_at = now()
           where id = %s and order_number is null""",
        (number, me.id, deposit_id),
    )
    if done.rowcount == 0:
        raise Refused("이미 다른 선생님이 처리한 입금입니다. 목록을 새로 열어 주세요.")
    order = _lock_order(conn, number)
    assert order is not None
    if order["state"] == "paid" and not already:
        _tell(conn, order, church)
    return order


def confirm(conn: Conn, church: Church, number: int, reason: str, me: Teacher) -> None:
    """일부만 입금된 신청의 직접 확정. 입금 확인 안내도 함께 보낸다."""
    _tell(conn, confirm_short(conn, number, reason, me), church)


def dismiss(conn: Conn, deposit_id: int, me: Teacher) -> None:
    """어느 신청의 입금도 아님."""
    done = conn.execute(
        """update personal.deposits set decided_by = %s, decided_at = now()
           where id = %s and order_number is null and decided_by is null""",
        (me.id, deposit_id),
    )
    if done.rowcount == 0:
        raise Refused("이미 처리한 입금입니다. 목록을 새로 열어 주세요.")


def release(conn: Conn, deposit_id: int) -> int | None:
    """연결이나 '신청 없음'을 해제한다. 해제한 입금은 자동으로 다시 연결하지 않는다."""
    row = conn.execute("select order_number, decided_by from personal.deposits where id = %s for update", (deposit_id,)).fetchone()
    if row is None or (row["order_number"] is None and row["decided_by"] is None):
        raise Refused("해제할 연결이 없습니다.")
    conn.execute("update personal.deposits set order_number = null, decided_by = null, decided_at = null where id = %s", (deposit_id,))
    number: int | None = row["order_number"]
    if number is None:
        return None
    conn.execute("update orders set short_reason = null, short_by = null, short_at = null where number = %s", (number,))
    order = _lock_order(conn, number)
    if order and order["state"] != "paid":
        letters.drop(conn, number, *letters.PAID)
    return number


def waiting(conn: Conn) -> int:
    row = conn.execute(
        "select count(*)::int as n from personal.deposits where order_number is null and decided_by is null"
    ).fetchone()
    assert row is not None
    return int(row["n"])
