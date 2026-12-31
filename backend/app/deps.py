"""요청마다 필요한 것: 데이터베이스 연결과 로그인한 계정."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import Cookie, Depends, HTTPException, Request
from psycopg_pool import ConnectionPool

from app import auth, guard, permissions, preferences, screens
from app.auth import Teacher
from app.config import Church, Settings
from app.db import Conn
from app.faces import EmbeddingCipher, FaceEngine
from app.images import PhotoStore
from app.links import Links
from app.forms import Refused as Refused
from app.sources import KST


@dataclass(frozen=True)
class Services:
    settings: Settings
    store: PhotoStore
    cipher: EmbeddingCipher
    engine: FaceEngine | None
    links: Links | None
    """외부 서비스 연결. 교회 밖에 열린 서버에는 없다."""


def now() -> datetime:
    return datetime.now(KST)


def today() -> date:
    return now().date()


def _conn(request: Request) -> Iterator[Conn]:
    pool: ConnectionPool[Conn] = request.app.state.pool
    with pool.connection() as conn:
        # 접속과 열람 기록에 함께 남는다(audit.record). 중간에 저장하는 요청이 있어 연결에 남기고, 요청마다 새로 정한다.
        conn.execute("select set_config('jw.address', %s, false)", (request.client.host if request.client else "",))
        yield conn


Db = Annotated[Conn, Depends(_conn, scope="function")]
"""저장이 끝난 뒤에 답한다. 기본값으로 두면 답을 먼저 보내, 화면이 곧바로 다시 읽은 목록에 방금 저장한 것이 없을 수 있다."""


def _address(request: Request) -> str:
    return guard.hidden_address(request, request.app.state.settings)


Address = Annotated[str, Depends(_address)]
"""접속한 주소의 해시. 틀린 횟수를 셀 때만 쓴다."""


def _church(request: Request, conn: Db) -> Church:
    base: Church = request.app.state.church
    return preferences.current(conn, base)


ChurchNow = Annotated[Church, Depends(_church)]
"""지금 적용된 교회 설정. 요청마다 새로 읽는다."""


WITH_TEMPORARY_PASSWORD = ("/api/me", "/api/me/password")
"""관리자가 정해 준 비밀번호를 쓰는 동안 열리는 주소."""


def _account(request: Request, conn: Db, jw_session: Annotated[str | None, Cookie()] = None) -> Teacher:
    account = auth.who_is(conn, jw_session) if jw_session else None
    if account is None:
        raise HTTPException(401, "로그인이 필요합니다.")
    if account.password_temporary and request.url.path not in WITH_TEMPORARY_PASSWORD:
        raise HTTPException(403, "새 비밀번호를 먼저 정해 주세요.")
    if account.view_only:
        if request.app.state.settings.photo_source != "demo":  # 누구나 아는 비밀번호이므로 실제 자료는 열지 않는다.
            raise HTTPException(401, "가상 자료가 있는 서버에서만 쓰는 계정입니다.")
        if request.method not in ("GET", "HEAD"):
            raise HTTPException(403, auth.VIEW_ONLY)
    return account


Account = Annotated[Teacher, Depends(_account)]
"""학생용 태블릿을 포함한 모든 계정. 태블릿에 열어 둘 기능에만 사용한다."""


def _teacher(request: Request, account: Account, conn: Db) -> Teacher:
    if account.role == "tablet":
        raise HTTPException(403, "선생님 화면에서만 사용할 수 있습니다.")
    if not permissions.is_admin(account):
        owners = screens.owners(request.method, request.scope["route"].path)
        if owners and screens.is_hidden(account, owners, screens.hidden(conn)):
            raise HTTPException(403, screens.CLOSED)
    return account


Me = Annotated[Teacher, Depends(_teacher)]


def _my_classes(me: Me, conn: Db, church: ChurchNow) -> list[int]:
    return permissions.my_classes(conn, me, today() if "roster" in church.modules else None)


MyClasses = Annotated[list[int], Depends(_my_classes)]
"""담임인 반과 오늘 대타로 맡은 반."""


def _admin(me: Me) -> Teacher:
    if not permissions.is_admin(me):
        raise HTTPException(403, "관리자 권한이 필요합니다.")
    return me


Admin = Annotated[Teacher, Depends(_admin)]


def module_on(*names: preferences.Module) -> Any:
    """켜지 않은 모듈의 주소를 모두 막는다. 라우터의 dependencies에 넣는다. 여러 개이면 하나만 켜도 열린다."""

    def check(church: ChurchNow) -> None:
        if not church.modules.intersection(names):
            raise HTTPException(403, "사용하지 않는 기능입니다. 관리자가 설정의 '기능과 연결'에서 켤 수 있습니다.")

    return Depends(check)


def confirm_password(conn: Conn, me: Teacher, password: str) -> None:
    """되돌리기 어려운 일을 하기 전에 본인의 비밀번호를 다시 확인한다."""
    try:
        auth.confirm(conn, me, password)
    except auth.LoginRefused as refusal:
        conn.commit()
        raise HTTPException(403, str(refusal)) from None
