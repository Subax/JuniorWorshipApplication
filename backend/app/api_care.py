"""결석 돌봄과 주간 요약. 돌봄은 모든 선생님에게, 요약은 교역자와 관리자에게만 보낸다."""

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StringConstraints

from app import care, permissions, weekly
from app.api_children import Child
from app.auth import Teacher
from app.db import log_access, log_view
from app.deps import ChurchNow, Db, Me, MyClasses, module_on, today
from app.folders import SUNDAY, upcoming_sunday


class ContactBody(BaseModel):
    kind: care.Kind
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


def care_router() -> APIRouter:
    api = APIRouter(prefix="/api/care", dependencies=[module_on("care")])

    @api.get("")
    def read_care(me: Me, conn: Db, church: ChurchNow, mine: MyClasses, everyone: bool = False) -> dict[str, Any]:
        """맡은 반이 있으면 그 반만 먼저 보낸다. everyone이면 모든 반을 보낸다."""
        found = care.for_screen(conn, church, today(), me, mine if mine and not everyone else None)
        shown = {child["id"] for kind in ("absences", "unclear", "birthdays") for child in found[kind]}
        log_view(conn, me.id, "결석 돌봄 조회", shown)
        return found | {"has_class": bool(mine)}

    @api.post("/{student_id}/contacts", status_code=201)
    def add_contact(body: ContactBody, child: Child, me: Me, conn: Db, church: ChurchNow) -> dict[str, int]:
        contact_id, revision = care.contact(conn, child["id"], body.kind, body.note, today(), me)
        log_access(conn, me.id, "아이 문서 기록 추가", str(child["id"]), [child["id"]])
        care.remind(conn, church, today())
        return {"id": contact_id, "revision": revision}

    @api.delete("/contacts/{contact_id}")
    def take_back(contact_id: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, bool]:
        """실행 취소. 오늘 내가 남긴 연락만 지운다."""
        student_id = care.take_back(conn, contact_id, today(), me)
        if student_id is None:
            raise HTTPException(404, "실행 취소할 연락 기록을 찾을 수 없습니다.")
        log_access(conn, me.id, "아이 문서 기록 실행 취소", str(student_id), [student_id])
        care.remind(conn, church, today())
        return {"ok": True}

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
        # 인쇄 모양이 문서 안에 있어 이 문서만 모양을 허락한다. 스크립트와 그림은 열리지 않는다.
        policy = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        return HTMLResponse(weekly.page(weekly.summary(conn, church, sunday, today())), headers={"Content-Security-Policy": policy})

    return api
