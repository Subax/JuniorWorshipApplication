"""행사 준비. 문서는 구글 드라이브의 행사 폴더에서 함께 고치고, 담당자와 마감일은 앱에서 관리한다."""

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import church_info
from app.db import Conn, Row, log_access
from app.deps import Admin, Db, Me, Services
from app.folders import Activity
from app.sources import PhotoSource, RemoteOther, RemotePhoto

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


def event_router(services: Services, drive: PhotoSource | None) -> APIRouter:
    api = APIRouter(prefix="/api")

    def connected() -> PhotoSource:
        if drive is None:
            raise HTTPException(503, "행사 문서용 구글 드라이브가 아직 연결되지 않았습니다.")
        return drive

    @api.get("/events")
    def read_events(me: Me, conn: Db) -> dict[str, Any]:
        events = conn.execute("select * from events order by held_on desc, id desc limit 30").fetchall()
        tasks = conn.execute(
            """select k.*, t.name as owner from event_tasks k left join teachers t on t.id = k.owner_id
               where k.event_id = any(%s) order by k.due_on, k.id""",
            ([event["id"] for event in events],),
        ).fetchall()
        for event in events:
            event["tasks"] = [task for task in tasks if task["event_id"] == event["id"]]
        return {
            "connected": drive is not None,
            "events": events,
            "teachers": conn.execute(
                "select id, name from teachers where active and role <> 'tablet' order by name, id"
            ).fetchall(),
        }

    @api.post("/events", status_code=201)
    def add_event(body: EventBody, me: Me, conn: Db) -> dict[str, int]:
        source = connected()
        folder_name = Activity(body.held_on, body.name.strip()).folder_name
        conn.execute("select pg_advisory_xact_lock(7314)")
        folder = next((f for f in source.list_folder(None).folders if f.name == folder_name), None)
        if folder is None:
            folder = source.create_folder(folder_name)
        event = conn.execute(
            """insert into events (name, held_on, folder_id, folder_link) values (%s, %s, %s, %s)
               on conflict (folder_id) do nothing returning id""",
            (body.name.strip(), body.held_on, folder.id, folder.link),
        ).fetchone()
        if event is None:
            raise HTTPException(409, "이미 만든 행사입니다.")
        for title, days_before in FIRST_TASKS:
            conn.execute(
                "insert into event_tasks (event_id, title, due_on) values (%s, %s, %s)",
                (event["id"], title, body.held_on - timedelta(days=days_before)),
            )
        return {"id": event["id"]}

    @api.get("/events/{event_id}/files")
    def read_files(event_id: int, me: Me, conn: Db) -> list[dict[str, Any]]:
        event = conn.execute("select folder_id from events where id = %s", (event_id,)).fetchone()
        if event is None:
            raise HTTPException(404, "행사를 찾을 수 없습니다.")
        listing = connected().list_folder(event["folder_id"])
        names = _student_names(conn)
        files: list[RemoteOther | RemotePhoto] = [*listing.others, *listing.photos]
        return [
            {"name": file.name, "link": file.link, "has_student_name": any(name in file.name for name in names)}
            for file in files
        ]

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

    @api.get("/mottos")
    def read_mottos(me: Me, conn: Db) -> list[Row]:
        found = church_info.mottos(conn, services.church)
        return [{"year": year, "text": found[year]} for year in sorted(found, reverse=True)]

    @api.put("/mottos/{year}")
    def set_motto(year: int, body: MottoBody, me: Admin, conn: Db) -> dict[str, bool]:
        conn.execute(
            "insert into mottos (year, text) values (%s, %s) on conflict (year) do update set text = excluded.text",
            (year, body.text.strip()),
        )
        log_access(conn, me.id, "표어 등록", str(year))
        return {"ok": True}

    return api


def _student_names(conn: Conn) -> list[str]:
    return [row["name"] for row in conn.execute("select distinct name from students where length(name) >= 2")]
