"""행사 준비. 문서는 구글 드라이브의 행사 폴더에서 함께 고치고, 담당자와 마감일은 앱에서 관리한다.

드라이브를 연결하지 않아도 행사를 등록하고, 폴더는 연결한 뒤에 만든다.
"""

import logging
from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import events, permissions, preferences
from app.api_drive import event_drive, show_file
from app.auth import Teacher
from app.db import Conn, Row, log_access
from app.deps import Admin, ChurchNow, Db, Me
from app.folders import Activity
from app.links import Links
from app.privacy import name_check
from app.sources import RemoteFolder, SourceError

log = logging.getLogger(__name__)

FIRST_TASKS = [("기획서 작성", 21), ("준비물 준비", 7), ("결산 정리", -7)]
"""(할 일, 행사일 며칠 전까지)"""


class EventBody(BaseModel):
    name: str
    held_on: date


class TaskBody(BaseModel):
    title: str = Field(min_length=1, max_length=60)
    owner_id: int | None
    due_on: date
    done: bool = False


class MottoBody(BaseModel):
    text: str = Field(min_length=1, max_length=60)


def _organizer(me: Me) -> Teacher:
    if not permissions.edits_orders(me):
        raise HTTPException(403, "행사 담당만 수정할 수 있습니다.")
    return me


Organizer = Annotated[Teacher, Depends(_organizer)]


def event_router(links: Links) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/events")
    def read_events(me: Me, conn: Db) -> dict[str, Any]:
        found = conn.execute("select * from events order by held_on desc, id desc limit 30").fetchall()
        tasks = conn.execute(
            """select k.*, t.name as owner from event_tasks k left join teachers t on t.id = k.owner_id
               where k.event_id = any(%s) order by k.due_on, k.id""",
            ([event["id"] for event in found],),
        ).fetchall()
        for event in found:
            event["tasks"] = [task for task in tasks if task["event_id"] == event["id"]]
        return {
            "connected": links.events(conn) is not None,
            "events": found,
            "teachers": conn.execute(
                "select id, name from teachers where active and role <> 'tablet' order by name, id"
            ).fetchall(),
        }

    def _folder(conn: Conn, name: str, held_on: date) -> RemoteFolder | None:
        """드라이브가 연결되지 않았거나 응답하지 않으면 폴더 없이 등록한다."""
        source = links.events(conn)
        try:
            return events.make_folder(conn, source, name, held_on) if source else None
        except SourceError as error:
            log.warning("행사 폴더를 만들지 못함: %s", error)
            return None

    @api.post("/events", status_code=201)
    def add_event(body: EventBody, me: Me, conn: Db) -> dict[str, int]:
        name = body.name.strip()
        Activity(body.held_on, name)  # 폴더 이름으로 쓸 수 있는 이름인지 먼저 확인한다.
        conn.execute("select pg_advisory_xact_lock(%s)", (events.LOCK,))
        if conn.execute("select 1 from events where name = %s and held_on = %s", (name, body.held_on)).fetchone():
            raise HTTPException(409, "이미 만든 행사입니다.")
        folder = _folder(conn, name, body.held_on)
        event = conn.execute(
            """insert into events (name, held_on, folder_id, folder_link) values (%s, %s, %s, %s)
               on conflict (folder_id) do nothing returning id""",
            (name, body.held_on, folder and folder.id, folder and folder.link),
        ).fetchone()
        if event is None:
            raise HTTPException(409, "이미 만든 행사입니다.")
        for title, days_before in FIRST_TASKS:
            conn.execute(
                "insert into event_tasks (event_id, title, due_on) values (%s, %s, %s)",
                (event["id"], title, body.held_on - timedelta(days=days_before)),
            )
        return {"id": event["id"]}

    @api.put("/events/{event_id}")
    def change_event(event_id: int, body: EventBody, me: Organizer, conn: Db) -> dict[str, bool]:
        """날짜를 옮기면 끼니와 할 일도 함께 옮기고 공지의 승인을 해제한다."""
        events.change(conn, event_id, body.name.strip(), body.held_on)
        log_access(conn, me.id, "행사 이름과 날짜 변경", str(event_id))
        return {"ok": True}

    @api.delete("/events/{event_id}")
    def remove_event(event_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        """신청이 있으면 거절한다. 드라이브의 폴더는 지우지 않는다."""
        if conn.execute("select 1 from events where id = %s", (event_id,)).fetchone() is None:
            raise HTTPException(404, "행사를 찾을 수 없습니다.")
        events.remove(conn, event_id)
        log_access(conn, me.id, "행사 삭제", str(event_id))
        return {"ok": True}

    @api.post("/events/{event_id}/folder")
    def make_event_folder(event_id: int, me: Me, conn: Db) -> dict[str, bool]:
        """드라이브를 연결하기 전에 등록한 행사의 폴더를 만든다."""
        events.link_folder(conn, event_drive(links, conn), event_id)
        return {"ok": True}

    @api.get("/events/{event_id}/files")
    def read_files(event_id: int, me: Me, conn: Db) -> list[dict[str, Any]]:
        event = conn.execute("select folder_id from events where id = %s", (event_id,)).fetchone()
        if event is None:
            raise HTTPException(404, "행사를 찾을 수 없습니다.")
        if event["folder_id"] is None:
            return []
        names = name_check(conn)
        return [show_file(entry, names) for entry in event_drive(links, conn).children([event["folder_id"]]) if not entry.is_folder]

    @api.post("/events/{event_id}/tasks", status_code=201)
    def add_task(event_id: int, body: TaskBody, me: Me, conn: Db) -> dict[str, bool]:
        conn.execute(
            "insert into event_tasks (event_id, title, owner_id, due_on, done) values (%s, %s, %s, %s, %s)",
            (event_id, body.title, body.owner_id, body.due_on, body.done),
        )
        return {"ok": True}

    @api.put("/event-tasks/{task_id}")
    def change_task(task_id: int, body: TaskBody, me: Me, conn: Db) -> dict[str, bool]:
        conn.execute(
            "update event_tasks set title = %s, owner_id = %s, due_on = %s, done = %s where id = %s",
            (body.title, body.owner_id, body.due_on, body.done, task_id),
        )
        return {"ok": True}

    @api.delete("/event-tasks/{task_id}")
    def remove_task(task_id: int, me: Me, conn: Db) -> dict[str, bool]:
        """실행 취소는 같은 내용을 다시 등록한다."""
        conn.execute("delete from event_tasks where id = %s", (task_id,))
        return {"ok": True}

    @api.get("/mottos")
    def read_mottos(me: Me, church: ChurchNow) -> list[Row]:
        found = church.mottos
        return [{"year": year, "text": found[year]} for year in sorted(found, reverse=True)]

    @api.put("/mottos/{year}")
    def set_motto(year: int, body: MottoBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, bool]:
        preferences.save(conn, church, "mottos", {"years": church.mottos | {year: body.text}}, me.id)
        log_access(conn, me.id, "표어 등록", str(year))
        return {"ok": True}

    return api

