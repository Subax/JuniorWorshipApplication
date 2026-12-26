import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Literal

from app.db import Conn

SESSION_DAYS = 30
MAX_FAILURES = 5
LOCK_MINUTES = 10

Role = Literal["admin", "teacher", "tablet"]


@dataclass(frozen=True)
class Teacher:
    id: int
    name: str
    role: Role


class LoginRefused(Exception):
    pass


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


_NOBODY = hash_password(secrets.token_hex())


def password_matches(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)), bytes.fromhex(digest))


def add_teacher(conn: Conn, login_id: str, name: str, password: str, role: Role, google_email: str | None) -> int:
    row = conn.execute(
        """insert into teachers (login_id, name, password_hash, role, google_email)
           values (%s, %s, %s, %s, %s) returning id""",
        (login_id, name, hash_password(password), role, google_email.lower() if google_email else None),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def log_in(conn: Conn, login_id: str, password: str) -> str:
    """성공하면 쿠키에 넣을 토큰을 돌려준다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    recent = conn.execute(
        "select count(*) as n from login_failures where login_id = %s and failed_at > now() - make_interval(mins => %s)",
        (login_id, LOCK_MINUTES),
    ).fetchone()
    assert recent is not None
    if recent["n"] >= MAX_FAILURES:
        raise LoginRefused(f"로그인 시도가 많아 {LOCK_MINUTES}분 동안 잠겼습니다.")
    row = conn.execute("select id, password_hash from teachers where login_id = %s and active", (login_id,)).fetchone()
    # 없는 아이디도 같은 시간이 걸리게 해서 아이디 존재 여부를 숨긴다.
    if not password_matches(password, row["password_hash"] if row else _NOBODY) or row is None:
        conn.execute("insert into login_failures (login_id) values (%s)", (login_id,))
        raise LoginRefused("아이디 또는 비밀번호가 맞지 않습니다.")
    conn.execute("delete from login_failures where login_id = %s", (login_id,))
    return open_session(conn, row["id"])


def open_session(conn: Conn, teacher_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "insert into sessions (token_hash, teacher_id, expires_at) values (%s, %s, now() + make_interval(days => %s))",
        (digest(token), teacher_id, SESSION_DAYS),
    )
    return token


def who_is(conn: Conn, token: str) -> Teacher | None:
    row = conn.execute(
        """select t.id, t.name, case when s.student_screen then 'tablet' else t.role end as role
           from sessions s join teachers t on t.id = s.teacher_id
           where s.token_hash = %s and s.expires_at > now() and t.active""",
        (digest(token),),
    ).fetchone()
    return Teacher(**row) if row else None


def open_student_screen(conn: Conn, token: str) -> None:
    """이 기기를 태블릿 권한으로 낮춘다. 되돌리려면 다시 로그인해야 한다."""
    conn.execute("update sessions set student_screen = true where token_hash = %s", (digest(token),))


def log_out(conn: Conn, token: str) -> None:
    conn.execute("delete from sessions where token_hash = %s", (digest(token),))


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
