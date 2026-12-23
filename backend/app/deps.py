"""요청마다 필요한 것: 데이터베이스 연결과 로그인한 계정."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request
from psycopg_pool import ConnectionPool

from app import auth
from app.auth import Teacher
from app.config import Church, Settings
from app.db import Conn
from app.faces import EmbeddingCipher, FaceEngine
from app.images import PhotoStore
from app.sources import KST, PhotoSource


class Refused(Exception):
    """업무 규칙에 맞지 않는 요청. 문구를 교사에게 그대로 보여 준다."""


@dataclass(frozen=True)
class Services:
    settings: Settings
    church: Church
    store: PhotoStore
    cipher: EmbeddingCipher
    source: PhotoSource | None
    engine: FaceEngine | None
    kakao_login: bool = False


def now() -> datetime:
    return datetime.now(KST)


def today() -> date:
    return now().date()


def _conn(request: Request) -> Iterator[Conn]:
    pool: ConnectionPool[Conn] = request.app.state.pool
    with pool.connection() as conn:
        yield conn


Db = Annotated[Conn, Depends(_conn)]


def _account(conn: Db, jw_session: Annotated[str | None, Cookie()] = None) -> Teacher:
    account = auth.who_is(conn, jw_session) if jw_session else None
    if account is None:
        raise HTTPException(401, "로그인이 필요합니다.")
    return account


Account = Annotated[Teacher, Depends(_account)]
"""학생용 태블릿을 포함한 모든 계정. 태블릿에 열어 둘 기능에만 사용한다."""


def _teacher(account: Account) -> Teacher:
    if account.role == "tablet":
        raise HTTPException(403, "선생님 화면에서만 사용할 수 있습니다.")
    return account


Me = Annotated[Teacher, Depends(_teacher)]


def _admin(me: Me) -> Teacher:
    if me.role != "admin":
        raise HTTPException(403, "관리자 권한이 필요합니다.")
    return me


Admin = Annotated[Teacher, Depends(_admin)]
