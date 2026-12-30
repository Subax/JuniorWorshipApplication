"""안전 카드와 사고 기록. 권한은 아이 문서와 같고, 볼 때마다 접속 기록을 남긴다.

반의 대타를 맡은 선생님은 그날 하루 그 반의 카드만 본다. 사고 기록은 열지 않는다.
"""

from typing import Any

from fastapi import APIRouter, HTTPException

from app import permissions, safety
from app.api_children import Child
from app.db import Row, log_access
from app.deps import ChurchNow, Db, Me, module_on, now, today


def safety_router() -> APIRouter:
    api = APIRouter(prefix="/api/safety", dependencies=[module_on("safety")])

    @api.get("/cards")
    def read_cards(me: Me, conn: Db, church: ChurchNow) -> list[dict[str, Any]]:
        found = safety.cards(conn, me, today(), "roster" in church.modules)
        log_access(conn, me.id, "안전 카드 조회", ",".join(str(card["id"]) for card in found))
        return found

    @api.get("/cards/{student_id}")
    def read_card(student_id: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        found = safety.cards(conn, me, today(), "roster" in church.modules, student_id)
        if not found:
            if permissions.opens_child(conn, me, student_id):
                raise HTTPException(404, "카드를 찾을 수 없습니다. 보관한 학생은 아이 문서에서 확인해 주세요.")
            raise HTTPException(403, "담당 반의 안전 카드만 열 수 있습니다.")
        log_access(conn, me.id, "안전 카드 조회", str(student_id))
        [card] = found
        return card if card["cover"] else card | {"incidents": safety.incidents(conn, student_id)}

    @api.get("/cards/{student_id}/incidents")
    def read_incidents(child: Child, me: Me, conn: Db) -> list[Row]:
        log_access(conn, me.id, "사고 기록 조회", str(child["id"]))
        return safety.incidents(conn, child["id"])

    @api.post("/cards/{student_id}/incidents", status_code=201)
    def add_incident(body: safety.Incident, child: Child, me: Me, conn: Db) -> dict[str, int]:
        incident_id = safety.record(conn, child["id"], body, me, now())
        log_access(conn, me.id, "사고 기록 추가", f"{child['id']}:{incident_id}")
        return {"id": incident_id}

    @api.post("/incidents/{incident_id}/corrections", status_code=201)
    def correct(incident_id: int, body: safety.Correction, me: Me, conn: Db) -> dict[str, int]:
        student_id = safety.owner(conn, incident_id)
        if student_id is None or not permissions.opens_child(conn, me, student_id):
            raise HTTPException(404, "사고 기록을 찾을 수 없습니다.")
        made = safety.record(conn, student_id, body, me, now(), incident_id)
        log_access(conn, me.id, "사고 기록 정정", f"{student_id}:{incident_id}:{made}")
        return {"id": made}

    return api
