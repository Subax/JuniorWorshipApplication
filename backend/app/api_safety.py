"""안전 카드와 사고 기록. 모든 선생님이 모든 아이의 것을 보고 사고 기록을 남긴다. 볼 때마다 열람 기록을 남긴다."""

from typing import Any

from fastapi import APIRouter, HTTPException

from app import permissions, safety
from app.api_children import Child
from app.db import Row, log_access, log_view
from app.deps import Db, Me, MyClasses, module_on, now, today


def safety_router() -> APIRouter:
    api = APIRouter(prefix="/api/safety", dependencies=[module_on("safety")])

    @api.get("/cards")
    def read_cards(me: Me, conn: Db, mine: MyClasses) -> list[Row]:
        found = safety.roster(conn, today(), mine)
        log_view(conn, me.id, "안전 카드 목록 조회", [child["id"] for child in found])
        return found

    @api.get("/cards/{student_id}")
    def read_card(child: Child, me: Me, conn: Db) -> dict[str, Any]:
        if child["archived_on"] is not None:
            raise HTTPException(404, "카드를 찾을 수 없습니다. 보관한 학생은 아이 문서에서 확인해 주세요.")
        log_view(conn, me.id, "안전 카드 조회", [child["id"]])
        return {
            **{name: child[name] for name in ("id", "name", "grade", "class_name")},
            **safety.card(conn, child["id"]),
            "can_edit": permissions.edits_child(conn, me, child["id"]),
        }

    @api.get("/cards/{student_id}/incidents")
    def read_incidents(child: Child, me: Me, conn: Db) -> list[dict[str, Any]]:
        log_view(conn, me.id, "사고 기록 조회", [child["id"]])
        editor = permissions.edits_child(conn, me, child["id"])
        return [row | {"can_correct": editor or row["teacher_id"] == me.id} for row in safety.incidents(conn, child["id"])]

    @api.post("/cards/{student_id}/incidents", status_code=201)
    def add_incident(body: safety.Incident, child: Child, me: Me, conn: Db) -> dict[str, int]:
        incident_id = safety.record(conn, child["id"], body, me, now())
        log_access(conn, me.id, "사고 기록 추가", f"{child['id']}:{incident_id}", [child["id"]])
        return {"id": incident_id}

    @api.post("/incidents/{incident_id}/corrections", status_code=201)
    def correct(incident_id: int, body: safety.Correction, me: Me, conn: Db) -> dict[str, int]:
        before = safety.found(conn, incident_id)
        if before is None:
            raise HTTPException(404, "사고 기록을 찾을 수 없습니다.")
        student_id = before["student_id"]
        if before["teacher_id"] != me.id and not permissions.edits_child(conn, me, student_id):
            raise HTTPException(403, "기록을 남긴 선생님과 담임, 교역자, 관리자만 정정할 수 있습니다.")
        made = safety.record(conn, student_id, body, me, now(), incident_id)
        log_access(conn, me.id, "사고 기록 정정", f"{student_id}:{incident_id}:{made}", [student_id])
        return {"id": made}

    return api
