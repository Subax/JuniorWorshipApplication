"""선생님 계정과 역할, 본인 설정."""

from datetime import date
from typing import Annotated, Any, Literal, Self

import psycopg
from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, Field, model_validator

from app import auth, manitto, passwords, teachers, todos
from app.api_logins import MyPasswordNowBody, advise
from app.auth import Duty, Role
from app.config import Short
from app.db import Row, log_access
from app.deps import Admin, ChurchNow, Db, Me, Refused, confirm_password, now, today
from app.forms import Day, Mobile

Password = Annotated[str, Field(min_length=10, max_length=200)]
Step = Literal["profile", "text_size", "practice"]
"""처음 쓰는 선생님의 세 단계: 이름과 반 확인, 글자 크기 선택, 첫 출석 연습."""
STEPS: tuple[Step, ...] = ("profile", "text_size", "practice")


class ServiceBody(BaseModel):
    """관리자가 적는 선생님의 기본 정보. 빠진 항목이 있으면 저장하지 않는다. 오래 열어 둔 이전 화면이 번호와 기간을 지우지 않게 한다."""

    name: Short
    phone: Mobile
    serves_from: Day
    serves_until: Day

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.serves_from and self.serves_until and self.serves_until < self.serves_from:
            raise ValueError("사역 종료일은 시작일과 같거나 그 뒤여야 합니다.")
        return self


class TeacherBody(ServiceBody, MyPasswordNowBody):
    login_id: Short
    password: Password
    phone: Mobile = None
    serves_from: Day = None
    serves_until: Day = None
    role: Role = "teacher"
    roles: list[Duty] = []


class PowersBody(MyPasswordNowBody):
    admin: bool
    roles: list[Duty]
    serves: bool = True
    """기도와 광고 순서에 포함하는지."""
    google_email: str | None = Field(default=None, max_length=200)


class NewPasswordBody(BaseModel):
    password: Password


class ResetPasswordBody(NewPasswordBody, MyPasswordNowBody):
    pass


class MyPasswordBody(NewPasswordBody):
    current: str = Field(default="", max_length=200)
    """관리자가 정해 준 비밀번호로 막 로그인했으면 비워 둔다."""


class MyScreenBody(BaseModel):
    text_size: Literal["normal", "large", "larger"] | None = None
    step: Step | None = None
    """방금 마친 단계."""


def teachers_router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/teachers")
    def read_teachers(me: Admin, conn: Db, stopped: bool = False) -> list[Row]:
        """stopped이면 사용을 중지한 선생님도 함께 돌려준다."""
        return teachers.listed(conn, stopped)

    @api.post("/teachers", status_code=201)
    def add_teacher(body: TeacherBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, int]:
        passwords.check(body.password, body.login_id)
        confirm_password(conn, me, body.my_password)
        if conn.execute("select 1 from teachers where lower(login_id) = lower(%s)", (body.login_id,)).fetchone():
            raise HTTPException(409, "이미 사용 중인 아이디입니다.")
        try:
            teacher_id = auth.add_teacher(conn, body.login_id, body.name, body.password, body.role, None)
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "이미 사용 중인 아이디입니다.") from None
        if body.role != "tablet":
            conn.execute("update teachers set password_temporary = true where id = %s", (teacher_id,))
            teachers.set_roles(conn, teacher_id, body.roles)
            teachers.change(conn, teacher_id, body.name, body.phone, body.serves_from, body.serves_until, church.worship_starts_at)
            if body.serves_from and body.serves_from >= today():
                # 새로 시작하는 선생님에게만 웰컴 마니또를 연결한다.
                manitto.connect(conn, teacher_id, church.worship_starts_at, now())
        log_access(conn, me.id, "교사 등록", str(teacher_id))
        return {"id": teacher_id}

    @api.put("/teachers/{teacher_id}")
    def change_teacher(teacher_id: int, body: ServiceBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, bool]:
        teachers.change(conn, teacher_id, body.name, body.phone, body.serves_from, body.serves_until, church.worship_starts_at)
        log_access(conn, me.id, "교사 수정", str(teacher_id))
        return {"ok": True}

    @api.put("/teachers/{teacher_id}/powers")
    def change_powers(teacher_id: int, body: PowersBody, me: Admin, conn: Db) -> dict[str, bool]:
        if teachers.powers(conn, teacher_id) != (body.admin, set(body.roles)):
            confirm_password(conn, me, body.my_password)
        teachers.empower(conn, teacher_id, body.admin, body.roles, body.serves, body.google_email or None)
        log_access(conn, me.id, "교사 권한 변경", f"{teacher_id}:{'관리자 ' if body.admin else ''}{' '.join(sorted(body.roles))}")
        return {"ok": True}

    @api.post("/teachers/{teacher_id}/password")
    def reset_password(teacher_id: int, body: ResetPasswordBody, me: Admin, conn: Db) -> dict[str, bool]:
        """새 비밀번호를 정하면 그 선생님의 모든 기기에서 다시 로그인해야 한다. 본인이 로그인하면 자기 비밀번호를 새로 정한다."""
        if teacher_id == me.id:
            raise Refused("내 비밀번호는 '내 설정'에서 바꿔 주세요.")
        row = conn.execute("select login_id from teachers where id = %s and role <> 'tablet'", (teacher_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "선생님을 찾을 수 없습니다.")
        passwords.check(body.password, row["login_id"])
        confirm_password(conn, me, body.my_password)
        auth.set_password(conn, teacher_id, body.password, temporary=True)
        advise(conn, teacher_id, False)
        log_access(conn, me.id, "교사 비밀번호 재설정", str(teacher_id))
        return {"ok": True}

    @api.post("/teachers/{teacher_id}/stop")
    def stop(teacher_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        teachers.stop(conn, teacher_id, me.id)
        return {"ok": True}

    @api.post("/teachers/{teacher_id}/resume")
    def resume(teacher_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        teachers.resume(conn, teacher_id)
        log_access(conn, me.id, "교사 사용 재개", str(teacher_id))
        return {"ok": True}

    @api.put("/me/password")
    def change_my_password(body: MyPasswordBody, me: Me, conn: Db, jw_session: Annotated[str, Cookie()]) -> dict[str, bool]:
        row = conn.execute("select login_id, password_hash from teachers where id = %s", (me.id,)).fetchone()
        assert row is not None
        if not me.password_temporary:
            confirm_password(conn, me, body.current)
        elif auth.password_matches(body.password, row["password_hash"]):
            raise Refused("관리자가 정해 준 비밀번호와 다르게 정해 주세요.")
        passwords.check(body.password, row["login_id"])
        auth.set_password(conn, me.id, body.password, jw_session)
        advise(conn, me.id, False)
        log_access(conn, me.id, "비밀번호 변경")
        return {"ok": True}

    @api.get("/me/screen")
    def read_my_screen(me: Me, conn: Db) -> dict[str, Any]:
        row = conn.execute(
            """select t.text_size, t.first_steps as steps,
                      array(select c.name from class_teachers h join classes c on c.id = h.class_id
                            where h.teacher_id = t.id order by c.name) as classes
               from teachers t where t.id = %s""",
            (me.id,),
        ).fetchone()
        assert row is not None
        return {**row, "next_step": next((step for step in STEPS if step not in row["steps"]), None)}

    @api.put("/me/screen")
    def change_my_screen(body: MyScreenBody, me: Me, conn: Db) -> dict[str, Any]:
        conn.execute(
            """update teachers set text_size = coalesce(%(size)s, text_size),
                 first_steps = case when %(step)s::text is null or %(step)s = any(first_steps) then first_steps
                                    else first_steps || %(step)s::text end where id = %(id)s""",
            {"size": body.text_size, "step": body.step, "id": me.id},
        )
        return read_my_screen(me, conn)

    @api.get("/todos")
    def read_todos(me: Me, conn: Db, church: ChurchNow) -> list[Row]:
        return todos.mine(conn, me, church.modules)

    @api.post("/todos/{todo_id}/done")
    def finish_todo(todo_id: int, me: Me, conn: Db) -> dict[str, bool]:
        if not todos.finish(conn, todo_id, me):
            raise HTTPException(404, "확인할 일을 찾을 수 없습니다.")
        return {"ok": True}

    @api.delete("/todos/{todo_id}/done")
    def reopen_todo(todo_id: int, me: Me, conn: Db) -> dict[str, bool]:
        if not todos.reopen(conn, todo_id, me):
            raise HTTPException(404, "실행 취소할 일을 찾을 수 없습니다.")
        return {"ok": True}

    return api
