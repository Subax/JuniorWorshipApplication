"""태블릿에서 선생님이 하는 일. 공용 비밀번호나 선생님의 비밀번호로 확인한 동안에만 이름이 열린다. 기기의 권한은 그대로 태블릿이다."""

from typing import Annotated, Any, Self

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator

from app import auth, tablet_pin, welcome
from app.auth import Teacher
from app.db import Conn, log_access, log_view
from app.deps import Account, ChurchNow, Db

Token = Annotated[str, Cookie()]


class UnlockBody(tablet_pin.Secret):
    login_id: Annotated[str, Field(max_length=100)] | None = None
    """개인 비밀번호와 함께 쓴다. 없으면 이 기기에서 아이들 화면을 연 선생님."""


class CompleterBody(BaseModel):
    """완료한 선생님. 목록에서 고르거나, 아이디가 없는 선생님이면 이름을 적는다."""

    teacher_id: int | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)] | None = None

    @model_validator(mode="after")
    def only_one(self) -> Self:
        if (self.teacher_id is None) == (self.name is None):
            raise ValueError("완료한 선생님의 이름을 선택해 주세요.")
        return self


def _checked(conn: Conn, account: Teacher, token: str) -> int:
    """확인한 계정. 공용 비밀번호로 열었으면 등록한 태블릿이나 화면을 연 선생님이다."""
    teacher_id = auth.checker(conn, token) if account.role == "tablet" else account.id
    if teacher_id is None:
        raise HTTPException(403, "선생님 확인 시간이 지났습니다. 비밀번호를 다시 입력해 주세요.")
    return teacher_id


def unlock_router() -> APIRouter:
    api = APIRouter(prefix="/api/tablet")

    @api.post("/teacher")
    def unlock(body: UnlockBody, account: Account, conn: Db, jw_session: Token) -> dict[str, bool]:
        """공용 비밀번호나 선생님의 비밀번호로 연다. 태블릿은 401을 받으면 연결이 끊긴 것으로 알기 때문에 403으로 거절한다."""
        try:
            if body.pin is not None:
                teacher_id = tablet_pin.open_check(conn, jw_session, body.pin)
            else:
                teacher_id = auth.open_check(conn, jw_session, body.login_id, body.password or "")
        except auth.LoginRefused as refusal:
            conn.commit()
            raise HTTPException(403, str(refusal)) from None
        log_access(conn, teacher_id, "태블릿 선생님 확인", str(account.id))
        return {"ok": True}

    @api.post("/teacher/keep")
    def keep(account: Account, conn: Db, jw_session: Token) -> dict[str, bool]:
        """화면을 만지는 동안 부른다."""
        return {"open": auth.keep_check(conn, jw_session)}

    @api.delete("/teacher")
    def lock(account: Account, conn: Db, jw_session: Token) -> dict[str, bool]:
        auth.close_check(conn, jw_session)
        return {"ok": True}

    @api.get("/newcomers")
    def read_newcomers(account: Account, conn: Db, church: ChurchNow, jw_session: Token) -> dict[str, Any]:
        """과정 중인 친구와, 완료한 선생님으로 고를 이름."""
        teacher_id = _checked(conn, account, jw_session)
        friends = welcome.in_course(conn, len(church.welcome))
        teachers = conn.execute("select id, name from teachers where active and role <> 'tablet' order by name, id").fetchall()
        log_view(conn, teacher_id, "태블릿 새 친구 조회", [friend["id"] for friend in friends])
        return {"friends": friends, "teachers": teachers}

    @api.post("/newcomers/{student_id}/weeks/{week}")
    def complete_week(
        student_id: int, week: int, body: CompleterBody, account: Account, conn: Db, church: ChurchNow, jw_session: Token
    ) -> dict[str, str]:
        checker_id = _checked(conn, account, jw_session)
        name = body.name
        if name is None:
            row = conn.execute(
                "select name from teachers where id = %s and active and role <> 'tablet'", (body.teacher_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(404, "명단에 없는 선생님입니다.")
            name = str(row["name"])
        welcome.complete_week(conn, student_id, week, len(church.welcome), checker_id, name, on_tablet=account.role == "tablet")
        log_access(conn, checker_id, "새 친구 과정 완료", f"{week}:태블릿", [student_id])
        return {"completer": name}

    return api
