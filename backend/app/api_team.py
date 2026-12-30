"""오늘 할 일, 순서, 마니또, 새 친구, 시상식."""

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from app import attendance, awards, backup, duties, manitto, permissions, screens, todos, welcome
from app.db import Row, log_access, log_view
from app.deps import Account, Admin, ChurchNow, Db, Me, now, today
from app.folders import upcoming_sunday
from app.textbook import Week


class SwapBody(BaseModel):
    wanted: bool


class PhoneBody(BaseModel):
    phone: Annotated[str, StringConstraints(pattern=r"^01[0-9]{8,9}$")] | None
    """None이면 알림 동의만 철회한다. 번호는 관리자가 관리하는 선생님 정보로 남는다."""


class MateBody(BaseModel):
    mate_id: int


class AttitudeBody(BaseModel):
    held_on: date
    score: Literal[1, 2, 3] | None
    before: Literal[1, 2, 3] | None = None
    """보내면 지금 값이 이것과 같을 때만 저장한다."""


class BallotBody(BaseModel):
    winners: list[awards.Winner]


def _month(text: str) -> date:
    try:
        return date.fromisoformat(f"{text}-01")
    except ValueError:
        raise HTTPException(422, "달은 2026-12 형식으로 입력합니다.") from None


def team_router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/today")
    def read_today(me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        duties.fill(conn, today())
        coming = duties.coming(conn, today())
        sunday = upcoming_sunday(today())
        questions = conn.execute(
            """select count(*)::int as n from photo_people pp join shown_photos p on p.id = pp.photo_id
               join students s on s.id = pp.student_id where pp.status = 'ask' and s.archived_on is null"""
        ).fetchone()
        assert questions is not None
        closed = screens.closed_to(me, church.hidden)
        return {
            "sunday": sunday,
            "duties": [d for d in coming if d["held_on"] == sunday and d["teacher_id"] == me.id],
            "swaps": [d for d in coming if d["swap_wanted"] and d["teacher_id"] != me.id and "worship" not in closed],
            "greetings": manitto.mine(conn, me),
            "photo_questions": questions["n"] if "review" not in closed else 0,
            "newcomers": len(welcome.journeys(conn, church.welcome)) if "newcomers" not in closed else 0,
            "backup_problem": backup.problem(conn, now()) if permissions.is_admin(me) else None,
            "todos": todos.mine(conn, me, church.modules),
        }

    @api.get("/duties")
    def read_duties(me: Me, conn: Db) -> list[Row]:
        duties.fill(conn, today())
        return duties.coming(conn, today())

    @api.post("/duties/{held_on}/{kind}/swap")
    def ask_swap(held_on: date, kind: duties.Kind, body: SwapBody, me: Me, conn: Db) -> dict[str, bool]:
        duties.ask_swap(conn, held_on, kind, me, body.wanted)
        return {"ok": True}

    @api.post("/duties/{held_on}/{kind}/take")
    def take_duty(held_on: date, kind: duties.Kind, me: Me, conn: Db) -> dict[str, bool]:
        duties.take(conn, held_on, kind, me)
        return {"ok": True}

    @api.get("/me/alerts")
    def read_my_alerts(me: Me, conn: Db) -> dict[str, Any]:
        row = conn.execute("select phone, alert_consent_on is not null as allowed from teachers where id = %s", (me.id,)).fetchone()
        assert row is not None
        return row

    @api.put("/me/alerts")
    def set_my_alerts(body: PhoneBody, me: Me, conn: Db) -> dict[str, bool]:
        conn.execute(
            "update teachers set phone = coalesce(%s, phone), alert_consent_on = %s where id = %s",
            (body.phone, today() if body.phone else None, me.id),
        )
        return {"ok": True}

    @api.post("/manittos/{teacher_id}/greeted")
    def greeted(teacher_id: int, me: Me, conn: Db) -> dict[str, bool]:
        manitto.greet(conn, teacher_id, me)
        return {"ok": True}

    @api.get("/textbook")
    def read_textbook(account: Account, church: ChurchNow) -> list[Week]:
        """교재에는 학생 정보가 없어 태블릿에서 본인 확인 없이 연다."""
        return church.welcome

    @api.get("/newcomers")
    def read_newcomers(me: Me, conn: Db, church: ChurchNow) -> dict[str, list[Row]]:
        found = {
            "newcomers": welcome.journeys(conn, church.welcome),
            "finished": welcome.finished(conn, church.welcome),
            "mates": welcome.mate_candidates(conn, today().year, church.grades[-1]),
        }
        log_view(conn, me.id, "새 친구 조회", [child["id"] for rows in found.values() for child in rows])
        return found

    @api.post("/newcomers/{student_id}/weeks/{week}")
    def start_week(student_id: int, week: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, bool]:
        welcome.start_week(conn, student_id, week, me.id, len(church.welcome))
        return {"ok": True}

    @api.delete("/newcomers/{student_id}/weeks/{week}")
    def undo_week(student_id: int, week: int, me: Me, conn: Db) -> dict[str, bool]:
        welcome.undo_week(conn, student_id, week)
        return {"ok": True}

    @api.post("/newcomers/{student_id}/weeks/{week}/complete")
    def complete_week(student_id: int, week: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, bool]:
        """완료한 선생님은 로그인한 선생님이다. 공용 태블릿에서는 api_tablet.py에서 이름을 받는다."""
        welcome.complete_week(conn, student_id, week, len(church.welcome), me.id, me.name, on_tablet=False)
        log_access(conn, me.id, "새 친구 과정 완료", str(week), [student_id])
        return {"ok": True}

    @api.delete("/newcomers/{student_id}/weeks/{week}/complete")
    def reopen_week(student_id: int, week: int, me: Me, conn: Db) -> dict[str, bool]:
        welcome.reopen_week(conn, student_id, week)
        log_access(conn, me.id, "새 친구 과정 완료 취소", str(week), [student_id])
        return {"ok": True}

    @api.post("/newcomers/{student_id}/mate")
    def connect_mate(student_id: int, body: MateBody, me: Me, conn: Db, church: ChurchNow) -> dict[str, bool]:
        welcome.connect_mate(conn, student_id, body.mate_id, len(church.welcome))
        return {"ok": True}

    @api.put("/attendance/{student_id}/attitude")
    def set_attitude(student_id: int, body: AttitudeBody, me: Me, conn: Db) -> dict[str, bool]:
        if "before" in body.model_fields_set:
            attendance.expect(conn, student_id, body.held_on, "attitude", body.before, body.score)
        awards.set_attitude(conn, student_id, body.held_on, body.score, me.id)
        return {"ok": True}

    @api.get("/awards/{month}")
    def read_ballot(month: str, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        found = awards.ballot(conn, _month(month), church)
        shown = [child["id"] for group in (*found["candidates"].values(), found["winners"]) for child in group]
        log_view(conn, me.id, "시상 후보 조회", shown, month)
        return found

    @api.put("/awards/{month}")
    def decide(month: str, body: BallotBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, bool]:
        if {winner.kind for winner in body.winners} - {award.id for award in church.awards}:
            raise HTTPException(422, "설정에 없는 시상입니다. 화면을 새로 열어 주세요.")
        awards.decide(conn, _month(month), body.winners)
        log_access(conn, me.id, "수상자 확정", month)
        return {"ok": True}

    return api
