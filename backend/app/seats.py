"""행사의 정원과 대기. 자리가 나면 다음 가정에 안내하고, 기한 안에 수락하면 자리가 정해진다.

- 자리를 바꾸는 일은 모두 orders.hold()를 먼저 부른 뒤에 한다. 그래서 동시에 신청해도 정원을 넘지 않는다.
- 자리 안내를 받은 가정도 정원에 포함한다. 기한이 지나면 취소되고 다음 가정에 안내한다.
"""

from datetime import datetime, time, timedelta

from app import letters
from app.db import Conn, Row
from app.forms import Refused
from app.sources import KST

UNDO = timedelta(minutes=1)
"""선생님이 취소한 자리를 비워 두는 시간. 실수로 취소하고 바로 되돌리는 동안 다른 가정에 안내하지 않는다."""
LAST_HOUR = 21
"""안내의 답을 받는 마지막 시각. 이보다 늦은 밤에 난 자리는 다음 날 안내한 것으로 본다."""


def reply_by(now: datetime) -> datetime:
    """안내한 다음 날 밤 9시까지."""
    day = (now.astimezone(KST) + timedelta(hours=24 - LAST_HOUR)).date() + timedelta(days=1)
    return datetime.combine(day, time(LAST_HOUR), KST)


def open_seats(conn: Conn, offer_id: int) -> tuple[int | None, int]:
    """(남은 자리, 대기 중인 가정 수). 정원이 없으면 남은 자리는 None. 접수함에 있는 신청까지 센다."""
    row = conn.execute(
        """select e.capacity, count(*) filter (where s.state in ('waiting', 'paid', 'received', 'offered'))::int as taken,
                  count(*) filter (where s.state = 'queued')::int as queued
           from shown_events e left join order_status s on s.offer_id = e.offer_id where e.offer_id = %s group by e.capacity""",
        (offer_id,),
    ).fetchone()
    if row is None:
        return None, 0
    return None if row["capacity"] is None else max(row["capacity"] - row["taken"], 0), row["queued"]


def has_room(conn: Conn, offer_id: int) -> bool:
    """새 신청에 바로 자리를 줄 수 있는지. 먼저 기다리는 가정이 있으면 자리가 있어도 대기한다."""
    free, queued = open_seats(conn, offer_id)
    return free is None or (free > 0 and queued == 0)


def move_up(conn: Conn, now: datetime) -> None:
    """기한이 지난 안내를 취소하고, 빈 자리만큼 다음 가정에 안내한다."""
    for late in conn.execute(
        "update orders set cancelled_at = %s where seat = 'offered' and offered_until < %s and cancelled_at is null returning number",
        (now, now),
    ).fetchall():
        letters.drop(conn, late["number"])
    waiting = conn.execute(
        """select distinct o.offer_id, (select count(*)::int from orders c where c.offer_id = o.offer_id and c.cancelled_at is not null
                                          and c.undo_until > now() and c.seat <> 'queued') as kept
           from orders o join shown_events e using (offer_id)
           where o.seat = 'queued' and o.cancelled_at is null and e.starts_on > %s""",
        (now.date(),),
    ).fetchall()
    for offer in waiting:
        free, _ = open_seats(conn, offer["offer_id"])
        conn.execute(
            """update orders set seat = 'offered', offered_until = %s where number in (
                 select number from orders where offer_id = %s and seat = 'queued' and cancelled_at is null
                 order by queued_at, number limit %s)""",
            (reply_by(now), offer["offer_id"], None if free is None else max(free - offer["kept"], 0)),
        )


def accept(conn: Conn, number: int, at: datetime) -> bool:
    done = conn.execute(
        """update orders set seat = 'held', queued_at = null, offered_until = null
           where number = %s and seat = 'offered' and offered_until >= %s and cancelled_at is null""",
        (number, at),
    )
    return done.rowcount == 1


def reseat(conn: Conn, order: Row, now: datetime) -> str | None:
    """취소했다가 복구한 신청. 취소한 직후이면 원래 순서와 자리로, 그 뒤에는 대기의 맨 뒤로 간다. 자리를 잃었으면 이유를 돌려준다."""
    if order["kind"] != "event":
        return None
    if order["starts_on"] <= now.date():
        raise Refused("이미 시작한 행사의 신청은 복구할 수 없습니다.")
    undone = order["undo_until"] is not None and order["undo_until"] > now
    free, _ = open_seats(conn, order["offer_id"])
    if undone and (order["seat"] == "queued" or free is None or free > 0):
        return None
    held = not undone and has_room(conn, order["offer_id"])
    # 자리가 있던 가정은 처음부터 기다린 가정보다 먼저 안내받는다.
    since = None if held else order["ordered_at"] if undone else now
    conn.execute(
        "update orders set seat = %s, queued_at = %s, offered_until = null where number = %s",
        ("held" if held else "queued", since, order["number"]),
    )
    if held:
        return None
    if undone:
        return "그사이 다른 가정이 자리를 받아 대기로 복구했습니다. 자리가 나면 가장 먼저 안내합니다."
    return "정원이 차서 대기의 맨 뒤로 복구했습니다."


def offered(conn: Conn) -> list[Row]:
    """자리 안내에 아직 답하지 않은 가정이 있는 행사와 그 수."""
    return conn.execute(
        """select e.id, e.name, count(*)::int as n from orders o join offers f on f.id = o.offer_id join events e on e.id = f.event_id
           where o.seat = 'offered' and o.cancelled_at is null group by e.id, e.name order by e.id"""
    ).fetchall()
