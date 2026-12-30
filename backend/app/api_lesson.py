"""공과 나눔지 화면. 교역자와 담임이 만들고, 모든 선생님이 보고 인쇄한다."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app import lesson, permissions
from app.auth import Teacher
from app.db import Conn, Row, log_access
from app.deps import ChurchNow, Db, Me, module_on
from app.links import Links, ai_desk

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Passage = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


def _editor(me: Me) -> Teacher:
    if not permissions.has(me, "pastor", "homeroom"):
        raise HTTPException(403, "교역자나 담임만 나눔지를 수정할 수 있습니다.")
    return me


Editor = Annotated[Teacher, Depends(_editor)]


class SheetBody(BaseModel):
    held_on: date
    title: Title
    passage: Passage = ""
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=lesson.MAX_TEXT)]
    by_hand: bool = False


class ChangeBody(BaseModel):
    revision: int
    title: Title
    passage: Passage = ""
    grades: Annotated[list[lesson.SheetGrade], Field(max_length=12)]


class ConfirmBody(BaseModel):
    revision: int


def _show(conn: Conn, sheet_id: int, me: Teacher, warning: str | None = None) -> dict[str, Any]:
    found = lesson.sheet(conn, sheet_id)
    if found is None:
        raise HTTPException(404, "나눔지를 찾을 수 없습니다.")
    return found | {"can_edit": permissions.has(me, "pastor", "homeroom"), "warning": warning}


def lesson_router(links: Links) -> APIRouter:
    api = APIRouter(prefix="/api/lesson", dependencies=[module_on("lesson")])

    @api.get("/sheets")
    def read_sheets(me: Me, conn: Db) -> list[Row]:
        return conn.execute(
            """select id, held_on, title, passage, coalesce(confirmed_revision = revision, false) as confirmed
               from lesson_sheets order by held_on desc, id desc limit 60"""
        ).fetchall()

    @api.get("/sermon")
    def read_sermon(held_on: date, me: Editor, conn: Db) -> dict[str, Any] | None:
        """확인 완료한 주일 원고가 없으면 null. 이때는 원고를 붙여 넣는다."""
        return lesson.sermon(conn, held_on)

    @api.post("/sheets", status_code=201)
    def add_sheet(body: SheetBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        desk = ai_desk(links, conn, church, me.id)
        sheet_id, warning = lesson.make(desk, church, body.held_on, body.title, body.passage, body.text, body.by_hand, me)
        return _show(conn, sheet_id, me, warning)

    @api.get("/sheets/{sheet_id}")
    def read_sheet(sheet_id: int, me: Me, conn: Db) -> dict[str, Any]:
        return _show(conn, sheet_id, me)

    @api.put("/sheets/{sheet_id}")
    def change_sheet(sheet_id: int, body: ChangeBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        warning = lesson.change(conn, sheet_id, body.revision, body.title, body.passage, body.grades, church)
        return _show(conn, sheet_id, me, warning)

    @api.post("/sheets/{sheet_id}/confirm")
    def confirm(sheet_id: int, body: ConfirmBody, me: Editor, conn: Db) -> dict[str, Any]:
        lesson.confirm(conn, sheet_id, body.revision, me)
        return _show(conn, sheet_id, me)

    @api.get("/sheets/{sheet_id}/print")
    def print_sheet(sheet_id: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return lesson.paper(_show(conn, sheet_id, me), church)

    @api.delete("/sheets/{sheet_id}")
    def remove(sheet_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        if conn.execute("delete from lesson_sheets where id = %s", (sheet_id,)).rowcount == 0:
            raise HTTPException(404, "나눔지를 찾을 수 없습니다.")
        log_access(conn, me.id, "나눔지 삭제", str(sheet_id))
        return {"ok": True}

    return api
