"""AI의 상태와 이번 달 사용량. 설정은 /api/settings/ai, 연결 키는 /api/connections/gemini에서 바꾼다."""

from typing import Any

from fastapi import APIRouter

from app import ai
from app.deps import Admin, ChurchNow, Db, Me
from app.links import Links, ai_desk


def ai_router(links: Links) -> APIRouter:
    api = APIRouter(prefix="/api/ai")

    @api.get("/status")
    def read_status(me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """AI 버튼을 보여 줄지 정한다. 꺼져 있으면 이유를 함께 준다."""
        problem = ai_desk(links, conn, church, me.id).problem
        return {"on": problem is None, "reason": problem}

    @api.get("/usage")
    def read_usage(me: Admin, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return {
            "spent": float(ai.spent(conn)), "limit": church.ai.monthly_limit, "uses": ai.usage(conn), "models": list(ai.PRICES),
            "notices": ai.notices(),
        }

    return api
