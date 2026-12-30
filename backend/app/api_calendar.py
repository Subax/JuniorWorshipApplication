"""행사 캘린더와 연간 일정표의 등록. 행사 화면 안에 있으므로 켜고 끄는 기능이 아니다."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import Field

from app import forms, permissions, plan, plan_scan, plan_table, schedule
from app.ai import AiUnavailable
from app.auth import Teacher
from app.config import Church
from app.db import Conn, Row, log_access
from app.deps import ChurchNow, Db, Me, Refused, today
from app.forms import BadValue
from app.links import Links, ai_desk
from app.schedule import PlanBody
from app.event_steps import STEPS, Step

Year = Annotated[int, Field(ge=2000, le=2100)]
OTHER_WAYS = "엑셀 파일을 올리거나 표를 복사해 붙여 넣으면 AI 없이 등록할 수 있습니다."


class StartBody(forms.Form):
    steps: list[Step]
    """행사에서 쓸 준비 단계."""


class TableBody(forms.Form):
    text: Annotated[str, Field(max_length=200_000)]
    """탭으로 칸을 나눈 표."""
    year: Year | None = None
    unsure: list[int] = []
    """AI가 정확히 읽지 못한 줄. 연도를 물은 뒤 다시 받을 때만 있다."""
    scanned: bool = False


def _editor(me: Me) -> Teacher:
    if not permissions.edits_calendar(me):
        raise HTTPException(403, "일정은 행사 담당과 교역자만 수정할 수 있습니다.")
    return me


Editor = Annotated[Teacher, Depends(_editor)]


def calendar_router(links: Links) -> APIRouter:
    api = APIRouter(prefix="/api/calendar")

    @api.get("")
    def read_calendar(year: Year, me: Me, conn: Db) -> dict[str, Any]:
        return {"items": schedule.year(conn, year), "can_edit": permissions.edits_calendar(me)}

    # 일정 한 건

    @api.post("/plans", status_code=201)
    def add_plan(body: PlanBody, me: Editor, conn: Db) -> dict[str, int]:
        plan_id = schedule.add(conn, body)
        log_access(conn, me.id, "일정 등록", str(plan_id))
        return {"id": plan_id}

    @api.put("/plans/{plan_id}")
    def change_plan(plan_id: int, body: PlanBody, me: Editor, conn: Db) -> dict[str, bool]:
        schedule.change(conn, plan_id, body)
        log_access(conn, me.id, "일정 변경", str(plan_id))
        return {"ok": True}

    @api.delete("/plans/{plan_id}")
    def remove_plan(plan_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        schedule.remove(conn, plan_id)
        log_access(conn, me.id, "일정 삭제", str(plan_id))
        return {"ok": True}

    @api.post("/plans/{plan_id}/restore")
    def restore_plan(plan_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        schedule.restore(conn, plan_id)
        log_access(conn, me.id, "일정 삭제 취소", str(plan_id))
        return {"ok": True}

    @api.post("/plans/{plan_id}/event", status_code=201)
    def start_event(plan_id: int, me: Editor, conn: Db, body: StartBody | None = None) -> dict[str, int]:
        """행사 준비를 시작한다."""
        event_id = schedule.start(conn, links.events(conn), plan_id, body.steps if body else STEPS)
        log_access(conn, me.id, "일정에서 행사 준비 시작", f"{plan_id}:{event_id}")
        return {"event_id": event_id}

    # 일정표

    def register(
        conn: Conn, me: Teacher, lines: plan_table.Lines, how: plan.How, year: int | None, name: str = "", unsure: list[int] | None = None
    ) -> dict[str, Any]:
        """연도를 알면 바로 등록한다. 모르면 읽은 표를 돌려주고 묻는다. 돌려준 표를 다시 보내므로 AI를 두 번 쓰지 않는다."""
        try:
            table = plan_table.read(lines, year, name, unsure or [])
        except plan_table.NoYear:
            now = today().year
            return {"needs_year": True, "years": [now, now + 1], "text": plan_table.join(lines), "unsure": unsure or [], "scanned": how == "scan"}
        import_id = plan.register(conn, table, how, me.id)
        log_access(conn, me.id, "일정표 등록", str(import_id))
        return {"needs_year": False, **plan.result(conn, import_id)}

    @api.post("/imports/table", status_code=201)
    def add_table(body: TableBody, me: Editor, conn: Db) -> dict[str, Any]:
        """붙여 넣은 표. AI를 쓰지 않는다."""
        return register(conn, me, plan_table.split(body.text), "scan" if body.scanned else "table", body.year, unsure=body.unsure)

    @api.post("/imports/files", status_code=201)
    def add_files(
        files: list[UploadFile], me: Editor, conn: Db, church: ChurchNow, year: Annotated[Year | None, Form()] = None
    ) -> dict[str, Any]:
        """엑셀 파일 하나, 또는 그림과 PDF. 그림과 PDF만 AI로 읽는다. 파일은 저장하지 않는다."""
        found = [(file.filename or "", _read(file)) for file in files[: plan_scan.MAX_FILES + 1]]
        name = " ".join(each for each, _ in found)
        if any([plan_scan.is_excel(*each) for each in found]):
            if len(found) > 1:
                raise BadValue("엑셀 파일은 한 번에 하나만 올릴 수 있습니다.")
            return register(conn, me, plan_table.excel(found[0][1]), "excel", year, name)
        if len(found) > plan_scan.MAX_FILES:
            raise BadValue(f"그림과 PDF는 한 번에 {plan_scan.MAX_FILES}개까지 올릴 수 있습니다.")
        lines, unsure = _scan(conn, church, me, found)
        return register(conn, me, lines, "scan", year, name, unsure)

    def _scan(conn: Conn, church: Church, me: Teacher, files: list[tuple[str, bytes]]) -> tuple[plan_table.Lines, list[int]]:
        try:
            return plan_scan.read(ai_desk(links, conn, church, me.id), files)
        except AiUnavailable as reason:
            raise Refused(f"{reason} {OTHER_WAYS}") from None

    @api.get("/imports")
    def read_imports(me: Editor, conn: Db) -> list[Row]:
        return plan.imports(conn)

    @api.get("/imports/{import_id}")
    def read_import(import_id: int, me: Editor, conn: Db) -> Row:
        return plan.result(conn, import_id)

    @api.post("/imports/{import_id}/undo")
    def undo_import(import_id: int, me: Editor, conn: Db) -> dict[str, Any]:
        done = plan.undo(conn, import_id)
        log_access(conn, me.id, "일정표 등록 취소", str(import_id))
        return done

    @api.post("/imports/{import_id}/redo")
    def redo_import(import_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        plan.redo(conn, import_id)
        log_access(conn, me.id, "일정표 등록 취소의 실행 취소", str(import_id))
        return {"ok": True}

    return api


def _read(file: UploadFile) -> bytes:
    data = file.file.read(plan_scan.MAX_BYTES + 1)
    if len(data) > plan_scan.MAX_BYTES:
        raise HTTPException(413, "파일 하나의 크기는 10MB까지입니다.")
    return data
