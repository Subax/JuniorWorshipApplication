"""행사마다 고르는 준비 단계와 직접 추가한 단계의 주소. 고치는 일은 행사 담당과 관리자만 한다. 보기는 행사 목록(/api/events)에 있다."""

from typing import Any

from fastapi import APIRouter

from app import event_steps, signups
from app.api_events import Organizer
from app.db import log_access
from app.deps import Db, module_on
from app.privacy import refuse_names


def event_steps_router() -> APIRouter:
    api = APIRouter(prefix="/api/events/{event_id}/steps", dependencies=[module_on("events")])

    @api.get("")
    def read_steps(event_id: int, me: Organizer, conn: Db) -> dict[str, Any]:
        """켠 단계와, 지금 끌 수 없는 단계의 이유."""
        event = signups.event(conn, event_id)
        return {
            "on": [step for step in event_steps.STEPS if step not in event["off_steps"]],
            "locked": event_steps.locked(conn, event),
        }

    @api.put("")
    def choose_steps(event_id: int, body: event_steps.StepsForm, me: Organizer, conn: Db) -> dict[str, bool]:
        event_steps.choose(conn, event_id, body.on)
        log_access(conn, me.id, "행사 준비 단계 선택", str(event_id))
        return {"ok": True}

    @api.post("/own", status_code=201)
    def add_step(event_id: int, body: event_steps.OwnStepForm, me: Organizer, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.name, body.note)
        return {"id": event_steps.add(conn, event_id, body), "warning": warning}

    @api.put("/own/{step_id}")
    def change_step(event_id: int, step_id: int, body: event_steps.OwnStepForm, me: Organizer, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.name, body.note)
        event_steps.change(conn, event_id, step_id, body)
        return {"warning": warning}

    @api.delete("/own/{step_id}")
    def remove_step(event_id: int, step_id: int, me: Organizer, conn: Db) -> dict[str, bool]:
        """실행 취소는 같은 내용을 다시 등록한다."""
        event_steps.remove(conn, event_id, step_id)
        return {"ok": True}

    return api
