"""로그인, 새 기기 확인, 내 기기."""

import asyncio
import threading
from collections.abc import AsyncIterator, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints

from app import auth, logins, passwords, todos
from app.api_intake import digits
from app.auth import LoginRefused, Teacher
from app.config import Settings
from app.db import Conn, log_access
from app.deps import Address, Admin, Db, Me, Refused, confirm_password

DEVICE_COOKIE = "jw_device"
WAIT_COOKIE = "jw_wait"
WAIT_PATH = "/api/login"

AT_ONCE, WAIT_S = 3, 10.0
TURNS = threading.BoundedSemaphore(AT_ONCE)

SessionCookie = Annotated[str, Cookie(alias="jw_session")]


class LoginBody(BaseModel):
    login_id: str = Field(max_length=100)
    password: str = Field(max_length=200)


class MyPasswordNowBody(BaseModel):
    my_password: str = Field(default="", max_length=200)
    """다른 선생님의 계정을 바꾸기 전에 확인하는 관리자 본인의 비밀번호. 훔친 로그인 하나로 다른 계정까지 넘어가지 않게 한다."""


class LoginCodeBody(BaseModel):
    code: Annotated[str, BeforeValidator(digits), StringConstraints(pattern=r"^[0-9]{8}$")]


async def _in_turn() -> AsyncIterator[None]:
    """로그인하지 않은 사람이 부르는 무거운 확인을 몇 개씩만 한다. 비밀번호 확인 한 번에 0.1초와 32MB가 든다.

    데이터베이스 연결을 잡기 전에 기다리므로, 로그인이 몰려도 앱을 쓰던 선생님의 화면은 느려지지 않는다.
    """
    waited = 0.0
    while not TURNS.acquire(blocking=False):
        if waited >= WAIT_S:
            raise HTTPException(503, "지금 로그인이 많습니다. 잠시 후 다시 시도해 주세요.")
        await asyncio.sleep(0.1)
        waited += 0.1
    try:
        yield
    finally:
        TURNS.release()


InTurn = Depends(_in_turn, scope="function")


class Door:
    """비밀번호나 카카오로 본인을 확인한 뒤에 모든 로그인이 거치는 길."""

    def __init__(self, settings: Settings, start_session: Callable[[Response, str], None]) -> None:
        self._settings = settings
        self._start_session = start_session

    @property
    def asks(self) -> bool:
        return self._settings.asks_new_devices

    def ask(self, conn: Conn, response: Response, teacher_id: int | None, login_id: str | None = None, weak: bool = False) -> None:
        """확인 번호를 기다리게 한다."""
        self._cookie(response, WAIT_COOKIE, logins.wait(conn, teacher_id, login_id, weak), logins.WAIT_MINUTES * 60, WAIT_PATH)

    def advise(self, conn: Conn, teacher_id: int, weak: bool) -> None:
        if self._settings.photo_source != "demo":  # 가상 자료만 있는 데모의 계정에는 권하지 않는다.
            advise(conn, teacher_id, weak)

    def enter(self, conn: Conn, request: Request, response: Response, teacher_id: int) -> bool:
        """로그인을 마치면 True. 처음 보는 기기이면 확인 번호를 기다리게 하고 False."""
        device_id = logins.known(conn, request.cookies.get(DEVICE_COOKIE), teacher_id)
        if device_id is None:
            if self.asks:
                self.ask(conn, response, teacher_id)
                return False
            device_id = self._remember(conn, request, response, teacher_id)
        self._start_session(response, auth.open_session(conn, teacher_id, device_id=device_id))
        return True

    def enter_with_code(self, conn: Conn, request: Request, response: Response, code: str, address: str) -> None:
        teacher_id, weak = logins.pass_code(conn, request.cookies.get(WAIT_COOKIE), code, address)
        device_id = self._remember(conn, request, response, teacher_id)
        logins.tell(conn, teacher_id, device_id, logins.name_of(request.headers.get("user-agent", "")))
        if weak is not None:
            self.advise(conn, teacher_id, weak)
        log_access(conn, teacher_id, "새 기기 로그인", str(device_id))
        response.delete_cookie(WAIT_COOKIE, path=WAIT_PATH)
        self._start_session(response, auth.open_session(conn, teacher_id, device_id=device_id))

    def keep(self, conn: Conn, request: Request, response: Response, account: Teacher, session: str) -> None:
        """앱을 열 때마다 기기를 기억하는 기간을 늘린다. 이 기능이 생기기 전의 로그인은 지금 기기를 등록한다."""
        if account.dedicated:
            return
        token = request.cookies.get(DEVICE_COOKIE)
        if logins.device_of(conn, session) is None:
            device_id = logins.known(conn, token, account.id)
            logins.attach(conn, session, device_id or self._remember(conn, request, response, account.id))
        elif token:
            self._keep_cookie(response, token)

    def _remember(self, conn: Conn, request: Request, response: Response, teacher_id: int) -> int:
        name = logins.name_of(request.headers.get("user-agent", ""))
        device_id, token = logins.remember(conn, teacher_id, name, request.cookies.get(DEVICE_COOKIE))
        self._keep_cookie(response, token)
        return device_id

    def _keep_cookie(self, response: Response, token: str) -> None:
        self._cookie(response, DEVICE_COOKIE, token, auth.KNOWN_DAYS * 86400, "/")

    def _cookie(self, response: Response, name: str, value: str, seconds: int, path: str) -> None:
        # 카카오에서 돌아오는 이동에도 기기를 알아볼 수 있도록 lax를 쓴다. 이 쿠키만으로는 아무것도 열리지 않는다.
        response.set_cookie(name, value, max_age=seconds, path=path, httponly=True, samesite="lax", secure=self._settings.secure_cookies)


def logins_router(settings: Settings, door: Door) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.post("/login", dependencies=[InTurn])
    def log_in(body: LoginBody, request: Request, response: Response, address: Address, conn: Db) -> dict[str, bool]:
        """code_needed이면 이 기기에서 확인 번호를 입력해야 한다. 비밀번호가 틀려도 같은 답을 해서 맞았는지 알 수 없게 한다."""
        login_id = body.login_id.strip()
        device_id = logins.known(conn, request.cookies.get(DEVICE_COOKIE), login_id=login_id)
        weak = passwords.problem(body.password, login_id) is not None
        try:
            if door.asks and device_id is None:
                door.ask(conn, response, auth.attempt(conn, login_id, body.password, address), login_id, weak)
                return {"ok": False, "code_needed": True}
            teacher_id = auth.identify(conn, login_id, body.password, address, device_id)
        except LoginRefused as refusal:
            conn.commit()
            raise HTTPException(401, str(refusal)) from None
        door.advise(conn, teacher_id, weak)
        entered = door.enter(conn, request, response, teacher_id)
        return {"ok": entered, "code_needed": not entered}

    @api.post("/login/code", dependencies=[InTurn])
    def pass_code(body: LoginCodeBody, request: Request, response: Response, address: Address, conn: Db) -> dict[str, bool]:
        try:
            door.enter_with_code(conn, request, response, body.code, address)
        except LoginRefused as refusal:
            conn.commit()
            raise HTTPException(401, str(refusal)) from None
        return {"ok": True}

    @api.get("/me/devices")
    def read_devices(me: Me, conn: Db, jw_session: SessionCookie) -> dict[str, Any]:
        """asks이면 새 기기에서 확인 번호가 필요하다."""
        return {"asks": door.asks, "devices": logins.listed(conn, me.id, jw_session)}

    @api.post("/me/devices/code")
    def make_my_code(me: Me, conn: Db) -> dict[str, Any]:
        log_access(conn, me.id, "새 기기 확인 번호", str(me.id))
        return {"code": logins.new_code(conn, me.id), "minutes": logins.CODE_MINUTES}

    @api.delete("/me/devices/{device_id}")
    def forget_device(device_id: int, me: Me, conn: Db) -> dict[str, bool]:
        if not logins.forget(conn, me.id, device_id):
            raise HTTPException(404, "기기를 찾을 수 없습니다.")
        log_access(conn, me.id, "내 기기 로그아웃", str(device_id))
        return {"ok": True}

    @api.post("/me/logout-everywhere")
    def leave_every_device(me: Me, conn: Db, response: Response, jw_session: SessionCookie) -> dict[str, bool]:
        """이 기기의 로그인도 끊기지만 기억에는 남아, 비밀번호만으로 다시 들어온다."""
        logins.log_out_everywhere(conn, me.id, logins.device_of(conn, jw_session))
        log_access(conn, me.id, "모든 기기 로그아웃", str(me.id))
        response.delete_cookie("jw_session")
        return {"ok": True}

    @api.post("/teachers/{teacher_id}/code")
    def make_code(teacher_id: int, body: MyPasswordNowBody, me: Admin, conn: Db) -> dict[str, Any]:
        confirm_password(conn, me, body.my_password)
        _teacher(conn, teacher_id)
        log_access(conn, me.id, "새 기기 확인 번호", str(teacher_id))
        return {"code": logins.new_code(conn, teacher_id), "minutes": logins.CODE_MINUTES}

    @api.post("/teachers/{teacher_id}/logout")
    def log_out_teacher(teacher_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        """휴대폰을 잃어버린 선생님의 모든 기기를 끊는다."""
        if teacher_id == me.id:
            raise Refused("내 기기는 '내 설정'에서 로그아웃해 주세요.")
        _teacher(conn, teacher_id)
        logins.log_out_everywhere(conn, teacher_id)
        log_access(conn, me.id, "교사 전체 로그아웃", str(teacher_id))
        return {"ok": True}

    return api


def advise(conn: Conn, teacher_id: int, weak: bool) -> None:
    """기준보다 약한 비밀번호를 쓰는 기존 계정. 막지 않고 본인의 할 일로만 권한다."""
    todos.keep(conn, weak, f"password:{teacher_id}", "계정", "더 안전한 비밀번호로 바꿔 주세요", "#/settings", teacher_id)


def _teacher(conn: Conn, teacher_id: int) -> None:
    if not conn.execute("select 1 from teachers where id = %s and role <> 'tablet' and active", (teacher_id,)).fetchone():
        raise HTTPException(404, "선생님을 찾을 수 없습니다.")
