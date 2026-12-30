"""행사 한 건의 등록, 이름과 날짜 변경, 삭제. 구글 드라이브의 폴더는 이름을 바꾸거나 지우지 않는다."""

import logging
from collections.abc import Collection
from datetime import date, timedelta

from app import event_notices, event_steps, orders, signups
from app.db import Conn
from app.deps import now
from app.folders import Activity
from app.forms import Refused
from app.sources import DocumentSource, RemoteFolder, SourceError

log = logging.getLogger(__name__)

LOCK = 7314
DATED = ("unpaid", "week", "eve", "after")
"""날짜가 정해진 공지. 행사의 날짜가 바뀌면 새 날짜에 맞춰 다시 보낸다."""
FIRST_TASKS = [("기획서 작성", 21, None), ("준비물 준비", 7, None), ("결산 정리", -7, "costs")]
"""(할 일, 행사일 며칠 전까지, 함께 숨길 준비 단계)"""


def add(
    conn: Conn, source: DocumentSource | None, name: str, held_on: date, ends_on: date | None = None,
    steps: Collection[event_steps.Step] = event_steps.STEPS,
) -> int:
    """행사와 첫 할 일을 만든다. 드라이브가 연결되지 않았거나 응답하지 않으면 폴더 없이 등록한다."""
    Activity(held_on, name)  # 폴더 이름으로 쓸 수 있는 이름인지 먼저 확인한다.
    off_steps = event_steps.off(steps)
    conn.execute("select pg_advisory_xact_lock(%s)", (LOCK,))
    if conn.execute("select 1 from events where name = %s and held_on = %s", (name, held_on)).fetchone():
        raise Refused("이미 만든 행사입니다.")
    try:
        folder = make_folder(conn, source, name, held_on) if source else None
    except SourceError as error:
        log.warning("행사 폴더를 만들지 못함: %s", error)
        folder = None
    event = conn.execute(
        """insert into events (name, held_on, ends_on, folder_id, folder_link, off_steps) values (%s, %s, %s, %s, %s, %s)
           on conflict (folder_id) do nothing returning id""",
        (name, held_on, None if ends_on == held_on else ends_on, folder and folder.id, folder and folder.link, off_steps),
    ).fetchone()
    if event is None:
        raise Refused("이미 만든 행사입니다.")
    for title, days_before, step in FIRST_TASKS:
        conn.execute(
            "insert into event_tasks (event_id, title, due_on, step) values (%s, %s, %s, %s)",
            (event["id"], title, held_on - timedelta(days=days_before), step),
        )
    return int(event["id"])


def make_folder(conn: Conn, source: DocumentSource, name: str, held_on: date) -> RemoteFolder:
    """이름이 같은 폴더가 있으면 그것을 쓴다."""
    conn.execute("select pg_advisory_xact_lock(%s)", (LOCK,))
    folder_name = Activity(held_on, name).folder_name
    known = next((entry for entry in source.children([source.root_id]) if entry.is_folder and entry.name == folder_name), None)
    return RemoteFolder(known.id, known.name, known.link) if known else source.create_folder(folder_name)


def link_folder(conn: Conn, source: DocumentSource, event_id: int) -> None:
    """드라이브 없이 등록한 행사의 폴더를 만든다."""
    event = signups.event(conn, event_id)
    conn.execute("select 1 from events where id = %s for update", (event_id,))
    if conn.execute("select 1 from events where id = %s and folder_id is not null", (event_id,)).fetchone():
        return
    folder = make_folder(conn, source, event["name"], event["starts_on"])
    if conn.execute("select 1 from events where folder_id = %s", (folder.id,)).fetchone():
        raise Refused("이름과 날짜가 같은 폴더를 다른 행사가 사용하고 있습니다. 행사 이름을 먼저 바꿔 주세요.")
    conn.execute("update events set folder_id = %s, folder_link = %s where id = %s", (folder.id, folder.link, event_id))


def change(conn: Conn, event_id: int, name: str, held_on: date) -> None:
    """날짜를 옮기면 끝나는 날, 식사, 식사 인원 마감, 남은 할 일과 직접 추가한 단계도 같은 날수만큼 옮긴다.

    보호자에게 알린 신청 마감일은 그대로 두고, 새 시작일보다 늦을 때만 시작일로 당긴다. 공지에는 이름과 날짜가 들어가므로 승인을 해제한다.
    """
    orders.hold(conn)
    before = signups.event(conn, event_id)
    Activity(held_on, name)  # 폴더 이름으로 쓸 수 있는 이름인지 확인한다.
    days = (held_on - before["starts_on"]).days
    if days and before["state"] not in (None, "draft") and min(before["starts_on"], held_on) <= now().date():
        raise Refused("이미 시작한 행사이거나 지난 날짜입니다. 신청을 받은 행사는 내일부터의 날짜로만 옮길 수 있습니다.")
    if not days and name == before["name"]:
        return
    conn.execute(
        "update events set name = %(name)s, held_on = held_on + %(days)s, ends_on = ends_on + %(days)s where id = %(id)s",
        {"name": name, "days": days, "id": event_id},
    )
    offer_id = before["offer_id"]
    if offer_id is not None:
        conn.execute("update offers set name = %s, closes_on = least(closes_on, %s) where id = %s", (name, held_on, offer_id))
        event_notices.unapprove(conn, offer_id)
    if not days:
        return
    shift = {"days": days, "event": event_id, "offer": offer_id, "now": now()}
    conn.execute("update event_tasks set due_on = due_on + %(days)s where event_id = %(event)s and not done", shift)
    conn.execute("update event_steps set due_on = due_on + %(days)s where event_id = %(event)s and not done", shift)
    conn.execute(
        """update event_forms set meals_lock_at = meals_lock_at + make_interval(days => %(days)s) where offer_id = %(offer)s""", shift
    )
    conn.execute(
        """update event_meals m set day = day + %(days)s,
             fixed = case when exists (select from event_forms f where f.offer_id = %(offer)s and f.meals_lock_at <= %(now)s) then fixed end
           where event_id = %(event)s""",
        shift,
    )
    conn.execute(
        """update letters l set key = l.key || ':' || %(old)s from orders o
           where o.number = l.order_number and o.offer_id = %(offer)s and split_part(l.key, ':', 2) = any(%(dated)s)""",
        {"old": before["starts_on"].isoformat(), "offer": offer_id, "dated": list(DATED)},
    )


def remove(conn: Conn, event_id: int) -> None:
    """신청이 하나도 없는 행사만 지운다. 할 일, 신청 양식, 영수증, 후기도 함께 사라진다."""
    orders.hold(conn)
    offer_id = signups.event(conn, event_id)["offer_id"]
    if conn.execute(
        """select 1 from orders where offer_id = %(id)s union all select 1 from intake.orders where offer_id = %(id)s limit 1""", {"id": offer_id}
    ).fetchone():
        raise Refused("신청 기록이 있는 행사는 삭제할 수 없습니다. 취소한 신청도 기록에 포함됩니다.")
    conn.execute("delete from todos where starts_with(href, %s)", (f"#/events/{event_id}/",))
    # 캘린더의 일정과 이어진 행사였으면 마지막 이름과 날짜의 일정으로 남긴다.
    conn.execute(
        """update plans p set title = e.name, starts_on = e.held_on, ends_on = coalesce(e.ends_on, e.held_on), dated = true
           from events e where e.id = p.event_id and e.id = %s""",
        (event_id,),
    )
    conn.execute("delete from events where id = %s", (event_id,))
