"""결석 돌봄과 주간 요약. 돌봄은 아이 문서를 열 수 있는 선생님에게, 요약은 교역자와 관리자에게만 보낸다."""

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StringConstraints

from app import care, permissions, weekly
from app.api_children import Child
from app.auth import Teacher
from app.db import log_access
from app.deps import ChurchNow, Db, Me, module_on, today
from app.folders import SUNDAY, upcoming_sunday


class ContactBody(BaseModel):
    kind: care.Kind
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


def care_router() -> APIRouter:
    api = APIRouter(prefix="/api/care", dependencies=[module_on("care")])

    @api.get("")
    def read_care(me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        log_access(conn, me.id, "결석 돌봄 조회")
        return care.for_screen(conn, church, today(), me)

    @api.post("/{student_id}/contacts", status_code=201)
    def add_contact(body: ContactBody, child: Child, me: Me, conn: Db, church: ChurchNow) -> dict[str, int]:
        revision = care.contact(conn, child["id"], body.kind, body.note, today(), me)
        log_access(conn, me.id, "아이 문서 기록 추가", str(child["id"]))
        care.remind(conn, church, today())
        return {"revision": revision}

    return api


def _pastor(me: Me) -> Teacher:
    if not permissions.has(me, "pastor"):
        raise HTTPException(403, "교역자와 관리자만 볼 수 있습니다.")
    return me


def _sunday(sunday: date | None = None) -> date:
    """고르지 않으면 가장 최근의 주일."""
    last = upcoming_sunday(today() - timedelta(days=6))
    if sunday is None:
        return last
    if sunday.weekday() != SUNDAY or sunday > last:
        raise HTTPException(422, "지난 주일의 날짜를 선택해 주세요.")
    return sunday


Sunday = Annotated[date, Depends(_sunday)]


def weekly_router() -> APIRouter:
    api = APIRouter(prefix="/api/weekly", dependencies=[module_on("weekly"), Depends(_pastor)])

    @api.get("")
    def read_summary(sunday: Sunday, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return weekly.summary(conn, church, sunday, today())

    @api.get("/print")
    def print_summary(sunday: Sunday, conn: Db, church: ChurchNow) -> HTMLResponse:
        return HTMLResponse(weekly.page(weekly.summary(conn, church, sunday, today())))

    return api
