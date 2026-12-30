"""토론을 돕는 AI. 모두 제안이며, 적용은 사람이 기존 기능(카드 묶기, 위키 저장)으로 한다.

의견 추가가 끝난 뒤에만 물을 수 있고, 카드를 쓴 사람의 이름은 읽지 않는다.
"""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app import ai, discussions, permissions, wiki_draft
from app.db import Conn, Row
from app.deps import ChurchNow, Db, Me, module_on, now
from app.forms import Form, Refused
from app.links import Links, ai_desk
from app.wiki_draft import Line

LABEL = "AI 제안"


class Bundle(Form):
    cards: list[int]
    reason: Line


class Bundles(Form):
    bundles: Annotated[list[Bundle], Field(max_length=20)]


class View(Form):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SummaryBody(BaseModel):
    by_hand: bool = False


def _open(conn: Conn, talk_id: int) -> Row:
    talk = discussions.open_talk(conn, talk_id, now())
    if talk is None:
        raise HTTPException(404, "토론을 찾을 수 없습니다.")
    return talk


def _cards(conn: Conn, talk: Row) -> tuple[list[Row], list[ai.Material]]:
    """투표를 마감하기 전의 카드. 번호는 무작위 순서라 쓴 차례를 알 수 없다."""
    discussions.at_stage(talk, discussions.VOTE)
    if talk["voting_closed_at"] is not None:
        raise Refused("투표가 마감되었습니다.")
    cards = conn.execute("select id, text from cards where discussion_id = %s order by id", (talk["id"],)).fetchall()
    question = "\n".join([talk["question"], *(f"조건: {limit}" for limit in talk["limits"])])
    return cards, [*(ai.Material("카드", card["text"]) for card in cards), ai.Material("토론의 질문", question)]


def discussion_ai_router(links: Links) -> APIRouter:
    api = APIRouter(prefix="/api/discussions/{talk_id}/ai", dependencies=[module_on("discussion")])

    @api.post("/bundles")
    def suggest_bundles(talk_id: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        cards, materials = _cards(conn, _open(conn, talk_id))
        found = ai.ask(ai_desk(links, conn, church, me.id), "card_bundles", materials, Bundles).value.bundles
        used: set[int] = set()
        bundles = []
        for bundle in found:
            numbers = set(bundle.cards)
            if len(numbers) > 1 and not numbers & used and all(1 <= n <= len(cards) for n in numbers):
                used |= numbers
                bundles.append({"cards": [cards[n - 1]["id"] for n in sorted(numbers)], "reason": bundle.reason})
        return {"label": LABEL, "bundles": bundles}

    @api.post("/question")
    def suggest_question(talk_id: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, str]:
        _, materials = _cards(conn, _open(conn, talk_id))
        found = ai.ask(ai_desk(links, conn, church, me.id), "missing_view", materials, View).value
        return {"label": LABEL, "question": found.question}

    @api.post("/summary", status_code=201)
    def summarize(talk_id: int, body: SummaryBody, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """끝난 토론을 위키 아이디어 페이지의 초안으로. 저장은 위키에서 사람이 한다."""
        talk = _open(conn, talk_id)
        if not permissions.has(me, "pastor", "events"):
            discussions.lead_only(talk, me)
        if "wiki" not in church.modules:
            raise Refused("주니어 위키를 사용하지 않는 상태입니다. 관리자가 설정의 '기능과 연결'에서 켤 수 있습니다.")
        return {"label": LABEL, "draft_id": wiki_draft.draft_discussion(ai_desk(links, conn, church, me.id), talk, body.by_hand, me)}

    return api
