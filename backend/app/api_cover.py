"""선생님 일정과 대타. 못 오는 날은 본인만 등록한다."""

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app import cover, duties
from app.deps import Db, Me, module_on, today
from app.folders import SUNDAY
from app.forms import BadValue

FARTHEST = timedelta(days=366)


class AwayBody(BaseModel):
    held_on: date


def cover_router() -> APIRouter:
    api = APIRouter(prefix="/api/cover", dependencies=[module_on("roster")])

    @api.get("")
    def read_cover(me: Me, conn: Db) -> dict[str, Any]:
        cover.sync(conn, today())
        return cover.for_screen(conn, me, today())

    @api.post("/away", status_code=201)
    def add_away(body: AwayBody, me: Me, conn: Db) -> dict[str, bool]:
        if body.held_on.weekday() != SUNDAY or not today() <= body.held_on <= today() + FARTHEST:
            raise BadValue("앞으로 1년 안의 주일을 선택해 주세요.")
        cover.add_away(conn, body.held_on, me, today())
        return {"ok": True}

    @api.delete("/away/{held_on}")
    def remove_away(held_on: date, me: Me, conn: Db) -> dict[str, bool]:
        cover.remove_away(conn, held_on, me, today())
        return {"ok": True}

    @api.post("/duties/{held_on}/{kind}/take")
    def take_duty(held_on: date, kind: duties.Kind, me: Me, conn: Db) -> dict[str, bool]:
        cover.take_duty(conn, held_on, kind, me, today())
        return {"ok": True}

    @api.delete("/duties/{held_on}/{kind}/take")
    def give_back_duty(held_on: date, kind: duties.Kind, me: Me, conn: Db) -> dict[str, bool]:
        cover.give_back_duty(conn, held_on, kind, me, today())
        return {"ok": True}

    @api.post("/classes/{cover_id}/take")
    def take_class(cover_id: int, me: Me, conn: Db) -> dict[str, bool]:
        cover.take_class(conn, cover_id, me, today())
        return {"ok": True}

    @api.delete("/classes/{cover_id}/take")
    def give_back_class(cover_id: int, me: Me, conn: Db) -> dict[str, bool]:
        cover.give_back_class(conn, cover_id, me, today())
        return {"ok": True}

    return api
