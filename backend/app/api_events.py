"""행사 준비. 문서는 구글 드라이브의 행사 폴더에서 함께 고치고, 담당자와 마감일은 앱에서 관리한다.

드라이브를 연결하지 않아도 행사를 등록하고, 폴더는 연결한 뒤에 만든다.
"""

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import event_steps, events, permissions, preferences, schedule
from app.api_drive import event_drive, show_file
from app.auth import Teacher
from app.db import Row, log_access
from app.deps import Admin, ChurchNow, Db, Me
from app.links import Links
from app.privacy import name_check


class EventBody(BaseModel):
    name: str
    held_on: date


class NewEventBody(EventBody):
    steps: list[event_steps.Step] = list(event_steps.STEPS)
    """행사에서 쓸 준비 단계."""


class TaskBody(BaseModel):
    title: str = Field(min_length=1, max_length=60)
    owner_id: int | None
    due_on: date
    done: bool = False
    step: Literal["costs"] | None = None
    """함께 숨길 준비 단계. 삭제한 할 일을 되돌릴 때 보내고, 수정할 때는 쓰지 않는다."""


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
        own = event_steps.own(conn, [event["id"] for event in found])
        for event in found:
            off = event.pop("off_steps")
            event["steps"] = [step for step in event_steps.STEPS if step not in off]
            event["own_steps"] = [{name: step[name] for name in step if name != "event_id"} for step in own if step["event_id"] == event["id"]]
            event["tasks"] = [task for task in tasks if task["event_id"] == event["id"] and task["step"] not in off]
        return {
            "connected": links.events(conn) is not None,
            "events": found,
            "teachers": conn.execute(
                "select id, name from teachers where active and role <> 'tablet' order by name, id"
            ).fetchall(),
        }

    @api.post("/events", status_code=201)
    def add_event(body: NewEventBody, me: Me, conn: Db) -> dict[str, int]:
        name = body.name.strip()
        event_id = events.add(conn, links.events(conn), name, body.held_on, steps=body.steps)
        schedule.link(conn, event_id, name, body.held_on)
        return {"id": event_id}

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
            "insert into event_tasks (event_id, title, owner_id, due_on, done, step) values (%s, %s, %s, %s, %s, %s)",
            (event_id, body.title, body.owner_id, body.due_on, body.done, body.step),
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

