"""토론 화면. 저장하는 글은 모두 학생 이름과 전화번호를 먼저 검사한다."""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app import discussions, ideas
from app.auth import Teacher
from app.db import Conn, Row, log_access
from app.deps import Account, Admin, ChurchNow, Db, Me, module_on, now, today
from app.privacy import refuse_names

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
Percent = Annotated[int, Field(ge=0, le=100)]


class TalkBody(BaseModel):
    question: Line
    limits: Annotated[list[Line], Field(max_length=3)] = []
    mode: discussions.Mode
    decider_id: int | None = None
    people: list[int] = []
    """함께할 선생님. 비워 두면 모두."""


class TextBody(BaseModel):
    text: Line


class DoneBody(BaseModel):
    done: bool


class BundleBody(BaseModel):
    cards: Annotated[list[UUID], Field(min_length=1, max_length=100)]


class VotesBody(BaseModel):
    ideas: Annotated[list[UUID], Field(max_length=ideas.VOTES)]


class PlaceBody(BaseModel):
    good: Percent
    easy: Percent


class DecisionBody(BaseModel):
    idea: UUID
    reason: Line


class PlanBody(BaseModel):
    title: Line
    owner_id: int
    due_on: date
    look_for: Line


class ReviewBody(BaseModel):
    result: ideas.Result
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class Option(BaseModel):
    emoji: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]
    label: Label


class PollBody(BaseModel):
    options: Annotated[list[Option], Field(min_length=3, max_length=3)]


class PickBody(BaseModel):
    choice: Annotated[int, Field(ge=0, le=2)]


def _open(conn: Conn, talk_id: int) -> Row:
    talk = discussions.open_talk(conn, talk_id, now())
    if talk is None:
        raise HTTPException(404, "토론을 찾을 수 없습니다.")
    return talk


def _show(conn: Conn, talk_id: int, me: Teacher, warning: str | None = None) -> dict[str, Any]:
    """토론 한 건의 화면. 이름은 5단계에서만 넣는다."""
    talk = _open(conn, talk_id)
    stage, leads = talk["stage"], discussions.leads(talk, me)
    n, shown = discussions.progress(conn, talk), discussions.cards(conn, talk, me)
    found = ideas.ideas(conn, talk, me)
    mine = conn.execute(
        "select done_at from discussion_people where discussion_id = %s and teacher_id = %s", (talk_id, me.id)
    ).fetchone()
    trial = ideas.trial(conn, talk)
    return {
        "id": talk_id,
        "question": talk["question"],
        "limits": talk["limits"],
        "mode": talk["mode"],
        "stage": stage,
        "stages": list(discussions.STAGES.values()),
        "due_at": talk["due_at"],
        "now": now(),
        "leads": leads,
        "decides": talk["decider_id"] == me.id,
        "can_go_on": leads and discussions.ready(conn, talk, now()),
        "people": n["people"],
        "done": n["done"],
        "i_am_done": mine is not None and mine["done_at"] is not None,
        "cards": shown,
        "hidden_cards": n["cards"] - len(shown),
        "ideas": found,
        "voters": ideas.voters(conn, talk),
        "voting_closed": talk["voting_closed_at"] is not None,
        "votes_left": ideas.VOTES - sum(row["my_vote"] for row in found),
        "decision": ideas.decision(talk, found),
        "plan": trial,
        "finished": trial is not None,
        "poll": ideas.poll(conn, talk),
        "draft": _draft(conn, talk) if stage == discussions.ASK and leads else None,
        "names": _names(conn, talk) if stage == discussions.PLAN else None,
        "warning": warning,
    }


def _draft(conn: Conn, talk: Row) -> dict[str, Any]:
    """질문을 고치는 사람이 이미 고른 값. 토론을 시작한 뒤에는 보내지 않는다."""
    people = conn.execute("select teacher_id from discussion_people where discussion_id = %s order by 1", (talk["id"],))
    return {"decider_id": talk["decider_id"], "people": [row["teacher_id"] for row in people]}


def _names(conn: Conn, talk: Row) -> dict[str, Any]:
    def name(teacher_id: int) -> str:
        row = conn.execute("select name from teachers where id = %s", (teacher_id,)).fetchone()
        assert row is not None
        return str(row["name"])

    people = conn.execute(
        """select t.name from discussion_people p join teachers t on t.id = p.teacher_id
           where p.discussion_id = %s order by t.name, t.id""",
        (talk["id"],),
    )
    return {"host": name(talk["host_id"]), "decider": name(talk["decider_id"]), "people": [row["name"] for row in people]}


def discussion_router() -> APIRouter:
    api = APIRouter(prefix="/api", dependencies=[module_on("discussion")])

    @api.get("/discussions")
    def read_list(me: Me, conn: Db) -> list[dict[str, Any]]:
        for row in conn.execute("select id from discussions where stage in (2, 3) order by id").fetchall():
            discussions.open_talk(conn, row["id"], now())
        return conn.execute(
            """select d.id, d.question, d.mode, d.stage, d.due_at, r.discussion_id is not null as finished, r.result,
                      (select count(*)::int from cards c where c.discussion_id = d.id) as cards,
                      (select count(*)::int from discussion_people p where p.discussion_id = d.id) as people
               from discussions d left join trials r on r.discussion_id = d.id
               order by r.discussion_id is not null, d.id desc limit 100"""
        ).fetchall()

    @api.post("/discussions", status_code=201)
    def add(body: TalkBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.question, *body.limits)
        return _show(conn, discussions.add(conn, me, **dict(body)), me, warning)

    @api.get("/discussions/teachers")
    def read_teachers(me: Me, conn: Db) -> list[Row]:
        """결정할 사람, 함께할 사람, 맡을 사람을 고르는 목록."""
        return conn.execute("select id, name from teachers where active and role <> 'tablet' order by name, id").fetchall()

    @api.get("/discussions/perspectives")
    def read_perspectives(me: Me, church: ChurchNow) -> Any:
        return church.perspectives

    @api.get("/discussions/seeds")
    def read_seeds(me: Me, conn: Db, like: Annotated[str, StringConstraints(max_length=200)] = "") -> list[Row]:
        return ideas.seeds(conn, like.strip())

    @api.get("/discussions/{talk_id}")
    def read(talk_id: int, me: Me, conn: Db) -> dict[str, Any]:
        return _show(conn, talk_id, me)

    @api.put("/discussions/{talk_id}")
    def change(talk_id: int, body: TalkBody, me: Me, conn: Db) -> dict[str, Any]:
        talk = _open(conn, talk_id)
        discussions.lead_only(talk, me)
        warning = refuse_names(conn, body.question, *body.limits)
        discussions.change(conn, talk, **dict(body))
        return _show(conn, talk_id, me, warning)

    @api.delete("/discussions/{talk_id}")
    def remove(talk_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        ideas.remove(conn, _open(conn, talk_id))
        log_access(conn, me.id, "토론 삭제", str(talk_id))
        return {"ok": True}

    @api.post("/discussions/{talk_id}/next")
    def go_on(talk_id: int, me: Me, conn: Db) -> dict[str, Any]:
        talk = _open(conn, talk_id)
        discussions.lead_only(talk, me)
        discussions.go_on(conn, talk, now())
        return _show(conn, talk_id, me)

    @api.post("/discussions/{talk_id}/extend")
    def extend(talk_id: int, me: Me, conn: Db) -> dict[str, Any]:
        talk = _open(conn, talk_id)
        discussions.lead_only(talk, me)
        discussions.extend(conn, talk, now())
        return _show(conn, talk_id, me)

    @api.post("/discussions/{talk_id}/cards", status_code=201)
    def write(talk_id: int, body: TextBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.text)
        discussions.write(conn, _open(conn, talk_id), me, body.text)
        return _show(conn, talk_id, me, warning)

    @api.put("/discussions/{talk_id}/cards/{card_id}")
    def rewrite(talk_id: int, card_id: UUID, body: TextBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.text)
        discussions.rewrite(conn, _open(conn, talk_id), me, card_id, body.text)
        return _show(conn, talk_id, me, warning)

    @api.delete("/discussions/{talk_id}/cards/{card_id}")
    def erase(talk_id: int, card_id: UUID, me: Me, conn: Db) -> dict[str, Any]:
        discussions.rewrite(conn, _open(conn, talk_id), me, card_id, None)
        return _show(conn, talk_id, me)

    @api.put("/discussions/{talk_id}/done")
    def finish_writing(talk_id: int, body: DoneBody, me: Me, conn: Db) -> dict[str, Any]:
        discussions.finish_writing(conn, _open(conn, talk_id), me, body.done, now())
        return _show(conn, talk_id, me)

    @api.post("/discussions/{talk_id}/draw")
    def draw(talk_id: int, me: Me, conn: Db) -> dict[str, Any]:
        discussions.draw(conn, _open(conn, talk_id), me)
        return _show(conn, talk_id, me)

    @api.put("/discussions/{talk_id}/cards/{card_id}/reply")
    def reply(talk_id: int, card_id: UUID, body: TextBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.text)
        discussions.reply(conn, _open(conn, talk_id), me, card_id, body.text)
        return _show(conn, talk_id, me, warning)

    @api.post("/discussions/{talk_id}/bundle")
    def bundle(talk_id: int, body: BundleBody, me: Me, conn: Db) -> dict[str, Any]:
        ideas.bundle(conn, _open(conn, talk_id), body.cards)
        return _show(conn, talk_id, me)

    @api.put("/discussions/{talk_id}/votes")
    def vote(talk_id: int, body: VotesBody, me: Me, conn: Db) -> dict[str, Any]:
        ideas.vote(conn, _open(conn, talk_id), me, body.ideas)
        return _show(conn, talk_id, me)

    @api.put("/discussions/{talk_id}/ideas/{idea}/place")
    def place(talk_id: int, idea: UUID, body: PlaceBody, me: Me, conn: Db) -> dict[str, Any]:
        ideas.place(conn, _open(conn, talk_id), idea, body.good, body.easy)
        return _show(conn, talk_id, me)

    @api.post("/discussions/{talk_id}/votes/close")
    def close_voting(talk_id: int, me: Me, conn: Db) -> dict[str, Any]:
        talk = _open(conn, talk_id)
        discussions.lead_only(talk, me)
        ideas.close_voting(conn, talk, now())
        return _show(conn, talk_id, me)

    @api.post("/discussions/{talk_id}/ideas/{idea}/worries", status_code=201)
    def worry(talk_id: int, idea: UUID, body: TextBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.text)
        ideas.worry(conn, _open(conn, talk_id), me, idea, body.text)
        return _show(conn, talk_id, me, warning)

    @api.post("/discussions/{talk_id}/decision")
    def decide(talk_id: int, body: DecisionBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.reason)
        ideas.decide(conn, _open(conn, talk_id), me, body.idea, body.reason, now())
        return _show(conn, talk_id, me, warning)

    @api.put("/discussions/{talk_id}/plan")
    def plan(talk_id: int, body: PlanBody, me: Me, conn: Db) -> dict[str, Any]:
        if body.due_on < today():
            raise HTTPException(422, "오늘이나 그 뒤의 날짜를 선택해 주세요.")
        warning = refuse_names(conn, body.title, body.look_for)
        ideas.plan(conn, _open(conn, talk_id), body.title, body.owner_id, body.due_on, body.look_for)
        return _show(conn, talk_id, me, warning)

    @api.put("/discussions/{talk_id}/review")
    def look_back(talk_id: int, body: ReviewBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = refuse_names(conn, body.note)
        ideas.look_back(conn, _open(conn, talk_id), body.result, body.note)
        return _show(conn, talk_id, me, warning)

    @api.put("/discussions/{talk_id}/poll")
    def open_poll(talk_id: int, body: PollBody, me: Me, conn: Db) -> dict[str, Any]:
        talk = _open(conn, talk_id)
        discussions.lead_only(talk, me)
        warning = refuse_names(conn, *(option.label for option in body.options))
        ideas.open_poll(conn, talk, [option.model_dump() for option in body.options])
        return _show(conn, talk_id, me, warning)

    @api.post("/discussions/{talk_id}/poll/close")
    def close_poll(talk_id: int, me: Me, conn: Db) -> dict[str, Any]:
        discussions.lead_only(_open(conn, talk_id), me)
        conn.execute("update polls set open = false where discussion_id = %s", (talk_id,))
        return _show(conn, talk_id, me)

    @api.get("/tablet/poll")
    def read_tablet_poll(account: Account, conn: Db) -> Row | None:
        return ideas.tablet_poll(conn)

    @api.post("/tablet/poll/{talk_id}")
    def pick(talk_id: int, body: PickBody, account: Account, conn: Db) -> dict[str, bool]:
        ideas.pick(conn, talk_id, body.choice)
        return {"ok": True}

    return api
