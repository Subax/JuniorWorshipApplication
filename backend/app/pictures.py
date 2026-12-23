"""학생용 태블릿의 본인 확인: 그림 비밀번호와 짧은 시간만 유효한 통과증."""

from datetime import datetime, timedelta
from typing import Annotated

from cryptography.fernet import Fernet, InvalidToken
from pydantic import Field

from app.auth import hash_password, password_matches
from app.db import Conn
from app.deps import Refused

PASS_SECONDS = 180
MAX_FAILURES = 5
LOCK = timedelta(minutes=10)

Pictures = Annotated[list[Annotated[int, Field(ge=0, le=8)]], Field(min_length=3, max_length=3)]
"""그림판의 자리 번호 세 개. 순서도 맞아야 한다."""


class Gate:
    def __init__(self, key: str) -> None:
        self._fernet = Fernet(key)

    def issue(self, student_id: int) -> str:
        return self._fernet.encrypt(f"tablet:{student_id}".encode()).decode()

    def admits(self, student_id: int, ticket: str | None) -> bool:
        try:
            return self._fernet.decrypt(ticket or "", ttl=PASS_SECONDS) == f"tablet:{student_id}".encode()
        except InvalidToken:
            return False


def save(conn: Conn, student_id: int, pictures: list[int]) -> None:
    conn.execute(
        """insert into picture_passwords (student_id, secret) values (%s, %s)
           on conflict (student_id) do update set secret = excluded.secret, failures = 0, locked_until = null""",
        (student_id, hash_password(_text(pictures))),
    )


def remove(conn: Conn, student_id: int) -> None:
    conn.execute("delete from picture_passwords where student_id = %s", (student_id,))


def check(conn: Conn, student_id: int, pictures: list[int] | None, now: datetime) -> bool:
    """비밀번호가 없는 학생은 이름만으로 통과한다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    row = conn.execute(
        "select secret, failures, locked_until from picture_passwords where student_id = %s for update", (student_id,)
    ).fetchone()
    if row is None:
        return True
    if row["locked_until"] and row["locked_until"] > now:
        raise Refused("그림이 여러 번 달랐어요. 선생님께 말해 주세요.")
    if pictures is not None and password_matches(_text(pictures), row["secret"]):
        conn.execute("update picture_passwords set failures = 0, locked_until = null where student_id = %s", (student_id,))
        return True
    failures = row["failures"] + 1
    locked = failures >= MAX_FAILURES
    conn.execute(
        "update picture_passwords set failures = %s, locked_until = %s where student_id = %s",
        (0 if locked else failures, now + LOCK if locked else None, student_id),
    )
    return False


def _text(pictures: list[int]) -> str:
    return "-".join(map(str, pictures))
