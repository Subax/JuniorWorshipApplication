import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from typing import Literal

from app.db import Conn

SESSION_DAYS = 30
DEVICE_DAYS = 400
"""교회에 두는 태블릿. 브라우저가 허용하는 쿠키의 최대 기간이며 쓸 때마다 다시 늘린다."""
MAX_FAILURES = 5
LOCK_MINUTES = 10
CHECK_MINUTES = 5
"""태블릿의 인원 확인을 만지지 않으면 다시 닫히는 시간. 화면(CheckTablet.tsx)의 시간과 같다."""

Role = Literal["admin", "teacher", "tablet"]
Duty = Literal["pastor", "homeroom", "events", "broadcast"]
"""교역자, 담임, 행사 담당, 방송반. 관리자 여부와 따로 여러 개를 맡는다."""


@dataclass(frozen=True)
class Teacher:
    id: int
    name: str
    role: Role
    dedicated: bool = False
    """처음부터 학생용으로 등록한 기기. 돌아갈 선생님 화면이 없다."""
    roles: list[Duty] = field(default_factory=list)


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


def check_lock(conn: Conn, login_id: str) -> None:
    recent = conn.execute(
        "select count(*) as n from login_failures where login_id = %s and failed_at > now() - make_interval(mins => %s)",
        (login_id, LOCK_MINUTES),
    ).fetchone()
    assert recent is not None
    if recent["n"] >= MAX_FAILURES:
        raise LoginRefused(f"시도가 많아 {LOCK_MINUTES}분 동안 잠겼습니다.")


def count_failure(conn: Conn, login_id: str) -> None:
    conn.execute("insert into login_failures (login_id) values (%s)", (login_id,))


def _identify(conn: Conn, login_id: str, password: str) -> int:
    """아이디와 비밀번호가 맞으면 선생님의 번호를 돌려준다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    check_lock(conn, login_id)
    row = conn.execute("select id, password_hash from teachers where login_id = %s and active", (login_id,)).fetchone()
    # 없는 아이디도 같은 시간이 걸리게 해서 아이디 존재 여부를 숨긴다.
    if not password_matches(password, row["password_hash"] if row else _NOBODY) or row is None:
        count_failure(conn, login_id)
        raise LoginRefused("아이디 또는 비밀번호가 맞지 않습니다.")
    conn.execute("delete from login_failures where login_id = %s", (login_id,))
    return int(row["id"])


def log_in(conn: Conn, login_id: str, password: str) -> str:
    """성공하면 쿠키에 넣을 토큰을 돌려준다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    return open_session(conn, _identify(conn, login_id, password))


def confirm(conn: Conn, me: Teacher, password: str) -> None:
    """중요한 일을 하기 전에 비밀번호를 다시 확인한다. 로그인과 같은 잠금 규칙을 쓴다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    row = conn.execute("select login_id, password_hash from teachers where id = %s", (me.id,)).fetchone()
    assert row is not None
    check_lock(conn, row["login_id"])
    if not password_matches(password, row["password_hash"]):
        count_failure(conn, row["login_id"])
        raise LoginRefused("비밀번호가 맞지 않습니다.")


def set_password(conn: Conn, teacher_id: int, password: str, keep_token: str | None = None) -> None:
    """비밀번호를 바꾸면 다른 기기의 로그인을 모두 끊는다."""
    row = conn.execute(
        "update teachers set password_hash = %s where id = %s returning login_id", (hash_password(password), teacher_id)
    ).fetchone()
    assert row is not None
    conn.execute(
        "delete from sessions where teacher_id = %s and token_hash <> %s", (teacher_id, digest(keep_token) if keep_token else b"")
    )
    conn.execute("delete from login_failures where login_id = %s", (row["login_id"],))


def open_session(conn: Conn, teacher_id: int, days: int = SESSION_DAYS) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "insert into sessions (token_hash, teacher_id, expires_at) values (%s, %s, now() + make_interval(days => %s))",
        (digest(token), teacher_id, days),
    )
    return token


def who_is(conn: Conn, token: str) -> Teacher | None:
    row = conn.execute(
        """select t.id, t.name, case when s.student_screen then 'tablet' else t.role end as role,
                  t.role = 'tablet' as dedicated,
                  case when s.student_screen then '{}'
                       else array(select r.role from teacher_roles r where r.teacher_id = t.id order by r.role) end as roles
           from sessions s join teachers t on t.id = s.teacher_id
           where s.token_hash = %s and s.expires_at > now() and t.active""",
        (digest(token),),
    ).fetchone()
    if row is None:
        return None
    if row["dedicated"]:
        # 설정의 '마지막 사용'. 요청마다 쓰지 않도록 10분에 한 번만 남긴다.
        conn.execute(
            """update sessions set seen_at = now()
               where token_hash = %s and (seen_at is null or seen_at < now() - interval '10 minutes')""",
            (digest(token),),
        )
    return Teacher(**row)


def open_student_screen(conn: Conn, token: str) -> None:
    """이 기기를 태블릿 권한으로 낮춘다. 되돌리려면 다시 로그인해야 한다."""
    conn.execute("update sessions set student_screen = true where token_hash = %s", (digest(token),))


def _opener(conn: Conn, token: str) -> str | None:
    """이 기기에서 학생용 화면을 연 선생님의 아이디. 학생용으로 등록한 기기에는 없다."""
    row = conn.execute(
        """select t.login_id from sessions s join teachers t on t.id = s.teacher_id
           where s.token_hash = %s and s.student_screen and t.role <> 'tablet'""",
        (digest(token),),
    ).fetchone()
    return str(row["login_id"]) if row else None


def leave_student_screen(conn: Conn, token: str, password: str) -> str:
    """학생용 화면을 연 선생님의 비밀번호를 확인하고 새 토큰을 돌려준다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    login_id = _opener(conn, token)
    if login_id is None:
        raise LoginRefused("이 기기에는 돌아갈 선생님 화면이 없습니다.")
    fresh = log_in(conn, login_id, password)
    log_out(conn, token)
    return fresh


def open_check(conn: Conn, token: str, login_id: str | None, password: str) -> int:
    """태블릿의 인원 확인을 연다. 아이디가 없으면 학생용 화면을 연 선생님으로 확인한다. 기기의 권한은 그대로 태블릿이다.

    실패 기록은 호출한 쪽에서 커밋해야 한다.
    """
    login_id = login_id or _opener(conn, token)
    if login_id is None:
        raise LoginRefused("선생님의 아이디를 함께 입력해 주세요.")
    teacher_id = _identify(conn, login_id, password)
    if conn.execute("select 1 from teachers where id = %s and role = 'tablet'", (teacher_id,)).fetchone():
        raise LoginRefused("선생님의 아이디로 확인해 주세요.")
    conn.execute(
        "update sessions set check_by = %s, check_until = now() + make_interval(mins => %s) where token_hash = %s",
        (teacher_id, CHECK_MINUTES, digest(token)),
    )
    return teacher_id


def checker(conn: Conn, token: str) -> int | None:
    """이 태블릿의 인원 확인을 연 선생님. 닫혀 있으면 None."""
    row = conn.execute(
        """select s.check_by from sessions s join teachers t on t.id = s.check_by
           where s.token_hash = %s and s.check_until > now() and t.active""",
        (digest(token),),
    ).fetchone()
    return int(row["check_by"]) if row else None


def keep_check(conn: Conn, token: str) -> bool:
    """만지는 동안 닫히는 때를 미룬다. 이미 닫혔으면 False."""
    if checker(conn, token) is None:
        return False
    conn.execute(
        "update sessions set check_until = now() + make_interval(mins => %s) where token_hash = %s", (CHECK_MINUTES, digest(token))
    )
    return True


def close_check(conn: Conn, token: str) -> None:
    conn.execute("update sessions set check_by = null, check_until = null where token_hash = %s", (digest(token),))


def keep_device(conn: Conn, token: str) -> None:
    """등록한 태블릿의 연결 기간을 다시 늘린다."""
    conn.execute(
        "update sessions set expires_at = now() + make_interval(days => %s) where token_hash = %s",
        (DEVICE_DAYS, digest(token)),
    )


def log_out(conn: Conn, token: str) -> None:
    conn.execute("delete from sessions where token_hash = %s", (digest(token),))


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
