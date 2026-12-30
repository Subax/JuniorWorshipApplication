"""보낼 편지함. 보호자에게 보내는 알림톡은 모두 여기를 지난다.

초안(draft) → 승인 → 10초 대기(waiting) → 발송 중(sending) → 발송(sent) 또는 실패(failed)

- 발송 중으로 저장한 뒤에 보낸다. 그 사이 프로그램이 꺼지거나 응답이 없으면 '확인 필요'(unsure)로 남기고 다시 보내지 않는다.
- 편지에는 신청 번호만 있다. 전화번호는 발송할 때 읽는다.
- 발송 업체가 연결되지 않았거나 문구가 승인되지 않은 동안에는 자동 안내를 만들지 않고, 할 일 한 줄로 알린다(off).
- 신청이 한꺼번에 몰리면 자동으로 보내지 않고 이유를 적은 초안으로 남긴다(_held).
- 보내기 직전에 신청의 상태를 다시 확인하고, 그 사이 상태가 바뀐 가정에는 보내지 않는다.
"""

import logging
import re
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Any

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.alerts import AlertNotSent, AlertRefused, Sender
from app.auth import Teacher
from app.config import AlertSettings, Church
from app.db import Conn, Row
from app.deps import now
from app.forms import Refused

log = logging.getLogger(__name__)

WAIT = timedelta(seconds=10)
"""승인한 뒤 취소할 수 있는 시간."""
PHONE_LIMIT, PHONE_SPAN = 3, timedelta(hours=24)
"""한 번호로 자동 발송하는 안내의 수. 넘으면 초안으로 남겨 사람이 승인한다. 신청 링크를 아는 사람이 남의 번호를 적을 수 있다."""
CHURCH_LIMIT, CHURCH_SPAN = 60, timedelta(hours=1)
"""교회 전체에서 자동 발송하는 '신청 확인'의 수. 입금이나 직원이 만든 안내는 세지 않는다."""
DAY_LIMIT, DAY = 100, timedelta(hours=24)
"""하루에 자동 발송하는 '신청 확인'의 수. 누군가 모르는 번호를 계속 적어도 교회 이름으로 나가는 안내와 요금이 여기서 멈춘다."""
RECEIVED = ("order_received", "event_received")
RETRY = timedelta(minutes=5)
STUCK = timedelta(minutes=2)
"""발송 업체의 응답을 기다리는 시간(20초)보다 길어야 한다."""
NAMES = {
    "order_received": "신청 확인", "order_paid": "입금 확인",
    "event_received": "행사 신청 확인", "event_paid": "참가 확정", "event_unpaid": "입금 안내", "event_soon": "행사 준비 안내",
    "event_after": "행사 후 안내", "event_seat": "대기 자리 안내",
}
RECEIVERS = {
    "order_received": ("waiting", "paid"), "order_paid": ("paid",),
    "event_received": ("waiting",), "event_paid": ("paid", "received"), "event_unpaid": ("waiting",),
    "event_soon": ("paid", "received"), "event_after": ("paid", "received"), "event_seat": ("offered",),
}
"""안내를 받는 신청의 상태."""
PAID = ("order_paid", "event_paid", "event_soon", "event_after")
"""확정된 신청에만 보내는 안내."""
UNKNOWN = "발송 결과를 알 수 없습니다. 솔라피의 발송 내역에서 확인해 주세요."


def off(alerts: AlertSettings, connected: bool, kinds: Collection[str]) -> str | None:
    """자동 안내가 나가지 않는 이유. 모두 나갈 수 있으면 None. kinds는 지금 받는 신청의 종류(book, event)."""
    if not kinds:
        return None
    if not connected:
        return "알림톡 발송 업체(솔라피)가 연결되지 않아 보호자 안내를 보내지 않습니다"
    needed = [name for name in NAMES if ("event" if name.startswith("event_") else "book") in kinds]
    missing = [NAMES[name] for name in needed if not alerts.templates.get(name)]
    return f"승인되지 않은 문구가 있어 보내지 않는 안내가 있습니다: {', '.join(missing)}" if missing else None


def received(conn: Conn, order: Row, church: Church, again: str = "") -> None:
    account = church.orders
    _add(
        conn, f"received:{order['number']}{again}", order, "order_received", church,
        {"계좌": f"{account.bank} {account.number} {account.holder}", "마감일": f"{order['closes_on'].month}월 {order['closes_on'].day}일"},
    )


def paid(conn: Conn, order: Row, church: Church) -> None:
    _add(conn, f"paid:{order['number']}", order, "order_paid", church, {})


def _add(conn: Conn, key: str, order: Row, template: str, church: Church, more: dict[str, str]) -> None:
    """같은 key의 편지는 한 번만 보낸다. 보내기 전에 취소한 편지만 다시 살아난다."""
    drop(conn, order["number"])  # 내용이 바뀌기 전의 안내는 보내지 않는다.
    if not church.alerts.templates.get(template):
        return
    variables = {"교회": church.name, "신청": order["offer"], "번호": str(order["number"]), "금액": f"{order['amount']:,}", **more}
    reason = _held(conn, order["number"], template, now()) if church.orders.auto_send else None
    conn.execute(
        """insert into letters (key, order_number, template, variables, state, send_after, reason)
           values (%(key)s, %(number)s, %(template)s, %(variables)s, %(state)s,
                   case when %(state)s = 'waiting' then now() + %(wait)s end, %(reason)s)
           on conflict (key) do update set variables = excluded.variables, state = excluded.state, send_after = excluded.send_after,
             reason = excluded.reason, approved_by = null, by_person = false, started_at = null where letters.state = 'cancelled'""",
        {
            "key": key, "number": order["number"], "template": template, "variables": Jsonb(variables), "reason": reason,
            "state": "waiting" if church.orders.auto_send and not reason else "draft", "wait": WAIT,
        },
    )


def _held(conn: Conn, number: int, template: str, at: datetime) -> str | None:
    """자동으로 보내지 않고 사람의 승인을 기다릴 이유. orders.hold()를 먼저 부르므로 동시에 세지 않는다."""
    row = conn.execute(
        """select count(*) filter (where p.phone = mine.phone and l.at > %(at)s - %(phone_span)s)::int as phone,
                  count(*) filter (where l.template = any(%(received)s) and l.at > %(at)s - %(church_span)s)::int as church,
                  count(*) filter (where l.template = any(%(received)s) and l.at > %(at)s - %(day)s)::int as day
           from (select order_number, template, greatest(send_after, started_at) as at from letters
                 where not by_person and state in ('waiting', 'sending', 'sent', 'unsure')) l
                left join personal.order_people p on p.number = l.order_number
                left join personal.order_people mine on mine.number = %(number)s
           where l.at > %(at)s - greatest(%(phone_span)s, %(church_span)s, %(day)s)""",
        {"number": number, "at": at, "received": list(RECEIVED), "phone_span": PHONE_SPAN, "church_span": CHURCH_SPAN, "day": DAY},
    ).fetchone()
    assert row is not None
    if row["phone"] >= PHONE_LIMIT:
        return f"같은 번호로 24시간 동안 {PHONE_LIMIT}건을 자동으로 보냈습니다. 확인한 뒤 보내 주세요."
    if template in RECEIVED and row["church"] >= CHURCH_LIMIT:
        return f"한 시간 동안 신청 확인을 {CHURCH_LIMIT}건 자동으로 보냈습니다. 확인한 뒤 보내 주세요."
    if template in RECEIVED and row["day"] >= DAY_LIMIT:
        return f"하루 동안 신청 확인을 {DAY_LIMIT}건 자동으로 보냈습니다. 확인한 뒤 보내 주세요."
    return None


def add_once(
    conn: Conn, key: str, number: int, template: str, variables: dict[str, str], approved_by: int, send: bool, at: datetime
) -> None:
    """행사 안내. 사람이 취소한 안내를 포함해 같은 key가 있으면 아무 일도 하지 않는다."""
    if conn.execute("select 1 from letters where key = %s", (key,)).fetchone():
        return
    reason = _held(conn, number, template, at) if send else None
    send = send and not reason
    conn.execute(
        """insert into letters (key, order_number, template, variables, state, approved_by, send_after, reason)
           values (%(key)s, %(number)s, %(template)s, %(variables)s, case when %(send)s then 'waiting' else 'draft' end, %(by)s,
                   case when %(send)s then now() + %(wait)s end, %(reason)s) on conflict (key) do nothing""",
        {
            "key": key, "number": number, "template": template, "variables": Jsonb(variables), "send": send,
            "by": approved_by if send else None, "wait": WAIT, "reason": reason,
        },
    )


def drop(conn: Conn, number: int, *templates: str) -> None:
    """아직 보내지 않은 안내를 거둔다. 사람이 취소한 것과 달리 조건이 다시 맞으면 새로 만들 수 있게 지운다."""
    conn.execute(
        """delete from letters where order_number = %(number)s and (%(templates)s::text[] = '{}' or template = any(%(templates)s))
             and state in ('draft', 'waiting', 'failed')""",
        {"number": number, "templates": list(templates)},
    )


def listed(conn: Conn, alerts: AlertSettings) -> list[dict[str, Any]]:
    rows = conn.execute(
        """select l.id, l.order_number as number, l.template, l.variables, l.state, l.reason, l.send_after, l.sent_at, l.created_at
           from letters l where l.state <> 'cancelled'
           order by l.state = 'sent', l.id desc limit 300"""
    ).fetchall()
    return [
        {
            **{name: value for name, value in row.items() if name != "variables"},
            "name": NAMES[row["template"]],
            "text": filled(alerts, row["template"], row["variables"]),
        }
        for row in rows
    ]


def filled(alerts: AlertSettings, template: str, variables: dict[str, str]) -> str:
    """실제로 발송되는 문구. 승인받은 문구가 있으면 그것을 보여 준다."""
    text = alerts.approved.get(template) if alerts.templates.get(template) else None
    return re.sub(r"#\{([^}]*)\}", lambda found: variables.get(found[1], found[0]), text or alerts.texts[template])


def approve(conn: Conn, letter_ids: list[int], me: Teacher) -> int:
    return conn.execute(
        """update letters set state = 'waiting', approved_by = %s, by_person = true, send_after = now() + %s, reason = null
           where id = any(%s) and state = 'draft'""",
        (me.id, WAIT, letter_ids),
    ).rowcount


def cancel(conn: Conn, letter_id: int) -> None:
    done = conn.execute(
        "update letters set state = 'cancelled' where id = %s and state in ('draft', 'waiting', 'failed')", (letter_id,)
    )
    if done.rowcount == 0:
        raise Refused("이미 발송을 시작했거나 취소된 안내입니다.")


def cancel_many(conn: Conn, letter_ids: list[int]) -> int:
    """고른 안내를 한 번에 제외한다. 이미 보냈거나 보냈는지 모르는 안내는 그대로 두고, 제외한 수를 돌려준다."""
    return conn.execute(
        "update letters set state = 'cancelled' where id = any(%s) and state in ('draft', 'waiting', 'failed')", (letter_ids,)
    ).rowcount


def resend(conn: Conn, letter_id: int, not_received: bool, me: Teacher) -> None:
    """결과를 모르는 안내는 받지 않은 것을 사람이 확인해야 다시 보낸다."""
    row = conn.execute("select state from letters where id = %s for update", (letter_id,)).fetchone()
    if row is None or row["state"] not in ("failed", "unsure"):
        raise Refused("다시 보낼 수 있는 안내가 아닙니다.")
    if row["state"] == "unsure" and not not_received:
        raise Refused("이미 발송되었을 수 있습니다. 솔라피의 발송 내역에서 확인한 뒤 다시 보내 주세요.")
    conn.execute(
        "update letters set state = 'waiting', reason = null, approved_by = %s, by_person = true, send_after = now() + %s where id = %s",
        (me.id, WAIT, letter_id),
    )


def settle(conn: Conn, letter_id: int) -> None:
    """발송 내역에서 보낸 것을 확인한 안내."""
    done = conn.execute(
        "update letters set state = 'sent', sent_at = started_at, reason = null where id = %s and state = 'unsure'", (letter_id,)
    )
    if done.rowcount == 0:
        raise Refused("확인이 필요한 안내가 아닙니다.")


def troubled(conn: Conn) -> int:
    row = conn.execute("select count(*)::int as n from letters where state in ('failed', 'unsure')").fetchone()
    assert row is not None
    return int(row["n"])


def held(conn: Conn) -> int:
    """자동 발송의 제한을 넘어 승인을 기다리는 안내."""
    row = conn.execute("select count(*)::int as n from letters where state = 'draft' and reason is not null").fetchone()
    assert row is not None
    return int(row["n"])


def send_due(pool: ConnectionPool[Conn], sender: Sender | None, alerts: AlertSettings, now: datetime) -> None:
    with pool.connection() as conn:
        conn.execute(
            "update letters set state = 'unsure', reason = %s where state = 'sending' and started_at < %s", (UNKNOWN, now - STUCK)
        )
    while letter := _take(pool, sender is not None, alerts, now):
        if letter["phone"] is None:
            continue
        assert sender is not None
        state, reason, after = "sent", None, None
        try:
            sender.send(letter["phone"], letter["template"], letter["variables"])
        except AlertRefused as refusal:
            state, reason = "failed", str(refusal)
        except AlertNotSent as outage:
            state, reason, after = "waiting", f"{outage}. 잠시 후 자동으로 다시 보냅니다.", now + RETRY
        except Exception:
            # 응답이 끊기면 이미 발송되었을 수 있다.
            state, reason = "unsure", UNKNOWN
        if reason:
            log.warning("안내 %s: %s", letter["id"], state)
        with pool.connection() as conn:
            conn.execute(
                """update letters set state = %(state)s, reason = %(reason)s, send_after = coalesce(%(after)s, send_after),
                     sent_at = case when %(state)s = 'sent' then %(now)s end where id = %(id)s and state = 'sending'""",
                {"state": state, "reason": reason, "after": after, "now": now, "id": letter["id"]},
            )


def _take(pool: ConnectionPool[Conn], connected: bool, alerts: AlertSettings, now: datetime) -> Row | None:
    """보낼 안내 하나를 '발송 중'으로 저장하고 돌려준다. 보낼 수 없으면 이유를 남기고 phone을 비운다."""
    with pool.connection() as conn:
        letter = conn.execute(
            """select l.id, l.template, l.variables, l.by_person, p.phone, (select s.state from order_status s where s.number = l.order_number) as status
               from letters l left join personal.order_people p on p.number = l.order_number
               where l.state = 'waiting' and l.send_after <= %s order by l.id limit 1 for update of l skip locked""",
            (now,),
        ).fetchone()
        if letter is None:
            return None
        state, reason = "sending", None
        if letter["phone"] is None or letter["status"] not in RECEIVERS[letter["template"]]:
            state = "cancelled"
        elif not connected:
            state, reason = "failed", "알림톡 발송 업체(솔라피)가 연결되지 않았습니다."
        elif not alerts.templates.get(letter["template"]):
            state, reason = "failed", f"'{NAMES[letter['template']]}' 문구가 아직 승인되지 않았습니다."
        if state == "failed" and not letter["by_person"]:
            # 만든 뒤에 연결이나 승인이 사라진 자동 안내. 실패로 쌓지 않는다.
            conn.execute("delete from letters where id = %s", (letter["id"],))
            return {**letter, "phone": None}
        conn.execute("update letters set state = %s, reason = %s, started_at = %s where id = %s", (state, reason, now, letter["id"]))
        return letter if state == "sending" else {**letter, "phone": None}
