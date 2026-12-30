"""카카오 로그인 주소. 카카오가 설정되지 않은 교회에서는 로그인 화면으로 돌려보낸다."""

import secrets
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app import auth, kakao
from app.api_logins import Door
from app.db import Conn, log_access
from app.deps import Db, Me, Refused, confirm_password
from app.kakao import Kakao, KakaoFailed
from app.links import Links

TRIP_COOKIE = "jw_kakao"


class PasswordBody(BaseModel):
    password: str = Field(max_length=200)


def kakao_router(links: Links, door: Door, secure: bool) -> APIRouter:
    api = APIRouter(prefix="/api")

    def leave(service: Kakao, response: Response, conn: Conn, teacher_id: int | None) -> str:
        state = kakao.depart(conn, teacher_id)
        # 카카오에서 돌아오는 이동에도 쿠키가 전달되도록 lax를 쓴다.
        response.set_cookie(
            TRIP_COOKIE, state, max_age=kakao.TRIP_MINUTES * 60, httponly=True, samesite="lax", secure=secure
        )
        return service.login_url(state)

    @api.get("/kakao/start")
    def start(conn: Db, jw_session: Annotated[str | None, Cookie()] = None) -> RedirectResponse:
        response = RedirectResponse("/", 303)
        # 카카오에 로그인된 기기에서는 비밀번호 없이 열리므로 학생용 화면에서는 막는다.
        account = auth.who_is(conn, jw_session) if jw_session else None
        service = links.kakao(conn)
        if service is None or (account and account.role == "tablet"):
            return response
        response.headers["location"] = leave(service, response, conn, None)
        return response

    @api.post("/me/kakao")
    def start_link(body: PasswordBody, me: Me, conn: Db, response: Response) -> dict[str, str]:
        """연결한 카카오로는 비밀번호 없이 들어오므로, 켜져 있는 화면이나 훔친 로그인만으로 연결하지 못하게 한다."""
        service = links.kakao(conn)
        if service is None:
            raise HTTPException(503, "카카오 로그인이 아직 연결되지 않았습니다.")
        confirm_password(conn, me, body.password)
        return {"url": leave(service, response, conn, me.id)}

    @api.get("/me/kakao")
    def read_link(me: Me, conn: Db) -> dict[str, bool]:
        row = conn.execute("select kakao_id is not null as linked from teachers where id = %s", (me.id,)).fetchone()
        assert row is not None
        return {"linked": row["linked"]}

    @api.delete("/me/kakao")
    def unlink(me: Me, conn: Db) -> dict[str, bool]:
        conn.execute("update teachers set kakao_id = null where id = %s", (me.id,))
        return {"ok": True}

    @api.get("/kakao/callback")
    def callback(
        request: Request, conn: Db, state: str = "", code: str = "", jw_kakao: Annotated[str | None, Cookie()] = None
    ) -> RedirectResponse:
        def back(page: str) -> RedirectResponse:
            response = RedirectResponse(f"/#/{page}", 303)
            response.delete_cookie(TRIP_COOKIE)
            return response

        # 이 브라우저가 시작한 요청인지 확인해서 다른 사람의 카카오 계정이 끼어들지 못하게 한다.
        if not jw_kakao or not secrets.compare_digest(jw_kakao.encode(), state.encode()):
            return back("login/failed")
        known, linking = kakao.arrive(conn, state)
        service = links.kakao(conn)
        if service is None or not known or not code:
            return back("settings" if linking else "login/failed")
        try:
            kakao_id = service.who(code)
        except KakaoFailed:
            return back("settings/kakao-failed" if linking else "login/failed")
        if linking is not None:
            try:
                kakao.link(conn, linking, kakao_id)
            except Refused:
                return back("settings/kakao-taken")
            log_access(conn, linking, "카카오 연결")
            return back("settings/kakao-linked")
        row = conn.execute(
            "select id from teachers where kakao_id = %s and active and role <> 'tablet'", (kakao_id,)
        ).fetchone()
        if row is None:
            return back("login/unlinked")
        response = back("")
        if not door.enter(conn, request, response, row["id"]):
            response.headers["location"] = "/#/login/code"
        return response

    return api
