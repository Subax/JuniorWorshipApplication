"""선생님 개인의 알림 창과, 관리자가 직접 만드는 알림."""

from typing import Annotated, Any

from fastapi import APIRouter, Body
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from app import alert_kinds, inbox
from app.db import Conn, log_access
from app.deps import Admin, ChurchNow, Db, Me, now
from app.forms import BadValue, reason
from app.privacy import refuse_names


class ReadBody(BaseModel):
    keys: Annotated[list[Annotated[str, Field(max_length=100)]], Field(max_length=500)]
    read: bool = True


class ActiveBody(BaseModel):
    on: bool


class TemplateBody(BaseModel):
    template_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


def _read(conn: Conn, raw: Any) -> tuple[alert_kinds.KindForm, str | None]:
    """확인한 양식과, 학생 이름일 수 있는 낱말의 안내. 카카오로도 나가는 문구이므로 분명한 학생 이름은 저장하지 않는다."""
    try:
        form = alert_kinds.KindForm.model_validate(raw)
    except ValidationError as error:
        raise BadValue(reason(error)) from None
    return form, refuse_names(conn, form.name, form.body)


def inbox_router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/inbox")
    def read_inbox(me: Me, conn: Db, church: ChurchNow) -> list[dict[str, Any]]:
        return inbox.read(conn, me, church, now())

    @api.put("/inbox")
    def mark(body: ReadBody, me: Me, conn: Db, church: ChurchNow) -> dict[str, bool]:
        inbox.mark(conn, me, church, now(), body.keys, body.read)
        return {"ok": True}

    @api.get("/alert-kinds")
    def read_kinds(me: Admin, conn: Db) -> dict[str, Any]:
        return {"kinds": alert_kinds.listed(conn), "teachers": alert_kinds.teachers(conn), "variables": alert_kinds.VARIABLES}

    @api.post("/alert-kinds", status_code=201)
    def add_kind(body: Annotated[Any, Body()], me: Admin, conn: Db) -> dict[str, Any]:
        form, warning = _read(conn, body)
        kind_id = alert_kinds.add(conn, form, now())
        log_access(conn, me.id, "알림 추가", str(kind_id))
        return {"id": kind_id, "warning": warning}

    @api.put("/alert-kinds/{kind_id}")
    def change_kind(kind_id: int, body: Annotated[Any, Body()], me: Admin, conn: Db) -> dict[str, Any]:
        form, warning = _read(conn, body)
        alert_kinds.change(conn, kind_id, form, now())
        log_access(conn, me.id, "알림 수정", str(kind_id))
        return {"id": kind_id, "warning": warning}

    @api.delete("/alert-kinds/{kind_id}")
    def remove_kind(kind_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        alert_kinds.remove(conn, kind_id)
        log_access(conn, me.id, "알림 삭제", str(kind_id))
        return {"ok": True}

    @api.post("/alert-kinds/{kind_id}/restore")
    def restore_kind(kind_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        alert_kinds.restore(conn, kind_id, now())
        log_access(conn, me.id, "알림 삭제 취소", str(kind_id))
        return {"ok": True}

    @api.put("/alert-kinds/{kind_id}/active")
    def switch_kind(kind_id: int, body: ActiveBody, me: Admin, conn: Db) -> dict[str, bool]:
        alert_kinds.switch(conn, kind_id, body.on, now())
        log_access(conn, me.id, "알림 다시 사용" if body.on else "알림 사용 중지", str(kind_id))
        return {"ok": True}

    @api.post("/alert-kinds/{kind_id}/send")
    def send_kind(kind_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        """작업 처리기가 1분 안에 보낸다."""
        alert_kinds.send_now(conn, kind_id, now())
        log_access(conn, me.id, "알림 지금 보내기", str(kind_id))
        return {"ok": True}

    @api.post("/alert-kinds/{kind_id}/approve")
    def approve_kind(kind_id: int, body: TemplateBody, me: Admin, conn: Db) -> dict[str, bool]:
        alert_kinds.approve(conn, kind_id, body.template_id)
        log_access(conn, me.id, "알림 승인 번호 등록", str(kind_id))
        return {"ok": True}

    return api
