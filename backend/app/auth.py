import hashlib
import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from app.db import Conn, Row

SESSION_DAYS = 30
IDLE_DAYS = 14
"""선생님의 로그인을 이만큼 쓰지 않으면 끊는다."""
DEVICE_DAYS = 400
"""교회에 두는 태블릿. 브라우저가 허용하는 쿠키의 최대 기간이며 쓸 때마다 다시 늘린다."""
KNOWN_DAYS = 90
"""확인 번호를 통과한 기기를 기억하는 기간. 쓸 때마다 다시 늘린다."""
MAX_FAILURES = 5
MAX_FOR_ID = 50
"""처음 보는 기기에서 아이디 하나를 모든 주소에서 틀릴 수 있는 횟수. 한 주소에서는 다섯 번이므로, 한두 사람이 다른 사람의 아이디를 잠글 수 없다."""
MAX_FROM_ADDRESS = 60
"""한 주소에서 틀릴 수 있는 횟수. 교회에서는 여러 선생님이 같은 주소로 접속하므로 넉넉하게 둔다."""
MAX_OVERALL = 1000
MAX_GUESSES = 200
"""태블릿과 방송실 맥의 등록 번호를 모든 주소에서 틀릴 수 있는 횟수. 여덟 자리 번호가 살아 있는 10분 동안 맞힐 확률은 50만분의 1이다."""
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
    password_temporary: bool = False
    """관리자가 정해 준 비밀번호를 아직 쓰고 있다. 새로 정할 때까지 다른 기능을 열지 않는다."""
    view_only: bool = False
    """둘러보기만 하는 데모 계정. 저장하는 요청은 deps.py가 모두 막는다."""


VIEW_ONLY = "열람 전용 계정에서는 저장하거나 바꿀 수 없습니다."


class LoginRefused(Exception):
    pass


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


NOBODY = hash_password(secrets.token_hex())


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


# 틀린 횟수는 login_failures에 이름마다 센다. 아이디는 그대로 쓰고, 그 밖의 셈은 ':'로 시작하는 이름을 쓴다.


def check_lock(conn: Conn, name: str, most: int = MAX_FAILURES) -> None:
    recent = conn.execute(
        "select count(*) as n from login_failures where login_id = %s and failed_at > now() - make_interval(mins => %s)",
        (name, LOCK_MINUTES),
    ).fetchone()
    assert recent is not None
    if recent["n"] >= most:
        raise LoginRefused(f"여러 번 틀려 {LOCK_MINUTES}분 동안 잠겼습니다. 잠시 후 다시 시도해 주세요.")


def count_failure(conn: Conn, name: str) -> None:
    conn.execute("insert into login_failures (login_id) values (%s)", (name,))
    conn.execute("delete from login_failures where failed_at < now() - interval '1 day'")


def check_crowd(conn: Conn, address: str) -> None:
    """처음 보는 기기에만 쓴다. 아이디나 번호를 바꿔 가며 시도하는 것을 접속한 주소와 전체 횟수로 막는다."""
    check_lock(conn, f":address:{address}", MAX_FROM_ADDRESS)
    check_lock(conn, ":all", MAX_OVERALL)


def count_crowd(conn: Conn, address: str) -> None:
    count_failure(conn, f":address:{address}")
    count_failure(conn, ":all")


def check_guesses(conn: Conn, name: str, address: str) -> None:
    """등록 번호 입력에 쓴다. 한 주소가 많이 틀려도 다른 곳의 등록은 막히지 않는다."""
    check_lock(conn, f"{name}:{address}")
    check_lock(conn, name, MAX_GUESSES)


def count_guess(conn: Conn, name: str, address: str) -> None:
    count_failure(conn, f"{name}:{address}")
    count_failure(conn, name)


def saved_id(conn: Conn, typed: str) -> str:
    """입력한 아이디를 저장된 아이디로 바꾼다. 휴대폰은 첫 글자를 대문자로 바꾸므로 대소문자를 구분하지 않는다. 없는 아이디는 소문자로 돌려준다."""
    typed = typed.strip()
    row = conn.execute(
        "select login_id from teachers where lower(login_id) = lower(%s) order by login_id = %s desc, id limit 1", (typed, typed)
    ).fetchone()
    return str(row["login_id"]) if row else typed.lower()


def _count_of(login_id: str) -> str:
    """':'로 시작하는 아이디를 입력해 다른 셈을 잠그지 못하게 한다."""
    return f"id{login_id}" if login_id.startswith(":") else login_id


def _one_at_a_time(conn: Conn, name: str) -> None:
    """같은 이름의 확인을 한꺼번에 보내 횟수 제한을 넘기지 못하게 한다. 기다리지 않으므로 연결이 쌓이지 않는다."""
    row = conn.execute("select pg_try_advisory_xact_lock(7320, hashtext(%s)) as mine", (name,)).fetchone()
    assert row is not None
    if not row["mine"]:
        raise LoginRefused("같은 확인이 진행 중입니다. 잠시 후 다시 시도해 주세요.")


def _matches(conn: Conn, login_id: str, password: str) -> int | None:
    row = conn.execute("select id, password_hash from teachers where login_id = %s and active", (login_id,)).fetchone()
    # 없는 아이디도 같은 시간이 걸리게 해서 아이디 존재 여부를 숨긴다.
    return int(row["id"]) if password_matches(password, row["password_hash"] if row else NOBODY) and row else None


def _identify(conn: Conn, login_id: str, password: str, count: str) -> int:
    """아이디와 비밀번호가 맞으면 선생님의 번호를 돌려준다. count는 틀린 횟수를 세는 이름. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    _one_at_a_time(conn, count)
    check_lock(conn, count)
    teacher_id = _matches(conn, login_id, password)
    if teacher_id is None:
        count_failure(conn, count)
        raise LoginRefused("아이디 또는 비밀번호가 맞지 않습니다.")
    conn.execute("delete from login_failures where login_id = %s", (count,))
    return teacher_id


def identify(conn: Conn, login_id: str, password: str, address: str, device_id: int | None) -> int:
    """로그인 화면의 확인. 확인을 마친 기기(device_id)는 따로 세어, 다른 사람이 아이디를 잠가도 본인은 들어온다."""
    if device_id is not None:
        return _identify(conn, login_id, password, f":device:{device_id}")
    check_crowd(conn, address)
    check_lock(conn, _count_of(login_id), MAX_FOR_ID)
    try:
        return _identify(conn, login_id, password, f":login:{address}:{login_id}")
    except LoginRefused:
        count_crowd(conn, address)
        count_failure(conn, _count_of(login_id))
        raise


def forget_waits(conn: Conn, teacher_id: int) -> None:
    """확인 번호를 기다리는 기기는 비밀번호부터 다시 입력하게 한다."""
    conn.execute("delete from login_waits where teacher_id = %s", (teacher_id,))


def check_code(conn: Conn, teacher_id: int, address: str, right: Callable[[], bool]) -> bool:
    """확인 번호 맞춰 보기. 번호는 모두가 함께 쓰므로, 틀린 횟수는 번호가 아니라 선생님과 접속한 주소로 센다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    name = f":code:{teacher_id}"
    check_crowd(conn, address)
    _one_at_a_time(conn, f"{name}:{address}")
    check_guesses(conn, name, address)
    if right():
        conn.execute("delete from login_failures where login_id = %s", (f"{name}:{address}",))
        return True
    count_guess(conn, name, address)
    count_crowd(conn, address)
    return False


def confirm(conn: Conn, me: Teacher, password: str) -> None:
    """중요한 일을 하기 전에 비밀번호를 다시 확인한다. 로그인과 따로 세므로 다른 사람이 아이디를 잠가도 쓸 수 있다.

    실패 기록은 호출한 쪽에서 커밋해야 한다.
    """
    count = f":confirm:{me.id}"
    _one_at_a_time(conn, count)
    check_lock(conn, count)
    row = conn.execute("select password_hash from teachers where id = %s", (me.id,)).fetchone()
    assert row is not None
    if not password_matches(password, row["password_hash"]):
        count_failure(conn, count)
        raise LoginRefused("비밀번호가 맞지 않습니다.")


def set_password(conn: Conn, teacher_id: int, password: str, keep_token: str | None = None, temporary: bool = False) -> None:
    """비밀번호를 바꾸면 다른 기기의 로그인을 모두 끊는다. temporary이면 본인이 처음 로그인할 때 다시 정한다. 열람 전용 계정은 스스로 바꿀 수 없으므로 정해 준 대로 쓴다."""
    row = conn.execute(
        "update teachers set password_hash = %s, password_temporary = %s and not view_only where id = %s returning login_id",
        (hash_password(password), temporary, teacher_id),
    ).fetchone()
    assert row is not None
    conn.execute(
        "delete from sessions where teacher_id = %s and token_hash <> %s", (teacher_id, digest(keep_token) if keep_token else b"")
    )
    forget_waits(conn, teacher_id)
    conn.execute(
        "delete from login_failures where login_id = %s or substring(login_id from '^:login:[^:]*:(.*)$') = %s",
        (_count_of(row["login_id"]), row["login_id"]),
    )


def open_session(conn: Conn, teacher_id: int, days: int = SESSION_DAYS, device_id: int | None = None) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "insert into sessions (token_hash, teacher_id, expires_at, device_id) values (%s, %s, now() + make_interval(days => %s), %s)",
        (digest(token), teacher_id, days, device_id),
    )
    return token


def who_is(conn: Conn, token: str) -> Teacher | None:
    """요청을 처리하기 전에 가장 먼저 부른다. 마지막 사용 시각을 남기면 바로 저장한다."""
    row = conn.execute(
        """select t.id, t.name, case when s.student_screen then 'tablet' else t.role end as role,
                  t.role = 'tablet' as dedicated,
                  case when s.student_screen then '{}'
                       else array(select r.role from teacher_roles r where r.teacher_id = t.id order by r.role) end as roles,
                  t.password_temporary, t.view_only, s.seen_at is null or s.seen_at < now() - interval '10 minutes' as stale
           from sessions s join teachers t on t.id = s.teacher_id
           where s.token_hash = %s and s.expires_at > now() and t.active
             and (t.role = 'tablet' or coalesce(s.seen_at, now()) > now() - make_interval(days => %s))""",
        (digest(token), IDLE_DAYS),
    ).fetchone()
    if row is None:
        return None
    if row.pop("stale"):
        # 설정의 '마지막 사용'. 요청마다 쓰지 않도록 10분에 한 번만 남기고, 같은 기기의 다른 요청을 기다리지 않는다.
        conn.execute(
            """with used as (
                 update sessions set seen_at = now()
                 where token_hash = (select token_hash from sessions where token_hash = %s for update skip locked) returning device_id
               )
               update login_devices d set seen_at = now(), expires_at = now() + make_interval(days => %s) from used where d.id = used.device_id""",
            (digest(token), KNOWN_DAYS),
        )
        conn.commit()
    return Teacher(**row)


def open_student_screen(conn: Conn, token: str) -> None:
    """이 기기를 태블릿 권한으로 낮춘다. 되돌리려면 다시 로그인해야 한다."""
    conn.execute("update sessions set student_screen = true where token_hash = %s", (digest(token),))


def opener(conn: Conn, token: str) -> Row | None:
    """이 기기에서 학생용 화면을 연 선생님과 그 기기의 번호. 학생용으로 등록한 기기에는 없다."""
    return conn.execute(
        """select t.id, t.login_id, s.device_id from sessions s join teachers t on t.id = s.teacher_id
           where s.token_hash = %s and s.student_screen and t.role <> 'tablet'""",
        (digest(token),),
    ).fetchone()


def leave_student_screen(conn: Conn, token: str, password: str) -> str:
    """학생용 화면을 연 선생님의 비밀번호를 확인하고 새 토큰을 돌려준다. 실패 기록은 호출한 쪽에서 커밋해야 한다.

    공용 비밀번호로 돌아오는 길은 tablet_pin.py에 있다.
    """
    teacher = opener(conn, token)
    if teacher is None:
        raise LoginRefused("이 기기에는 돌아갈 선생님 화면이 없습니다.")
    # 다른 곳에서 아이디를 잠가도 돌아올 수 있도록 이 기기로 센다.
    _identify(conn, teacher["login_id"], password, f":leave:{digest(token).hex()[:32]}")
    return reopen(conn, token, teacher)


def reopen(conn: Conn, token: str, teacher: Row) -> str:
    """학생용 화면의 로그인을 선생님의 로그인으로 바꾼다. 기기는 그대로 둔다. 비우면 훔친 로그인이 새 기기로 기억된다."""
    log_out(conn, token)
    return open_session(conn, teacher["id"], device_id=teacher["device_id"])


def open_check(conn: Conn, token: str, login_id: str | None, password: str) -> int:
    """태블릿의 인원 확인을 연다. 아이디가 없으면 학생용 화면을 연 선생님으로 확인한다. 기기의 권한은 그대로 태블릿이다.

    실패 기록은 호출한 쪽에서 커밋해야 한다.
    """
    account = tablet_account(conn, token)
    teacher = None if login_id else opener(conn, token)
    login_id = saved_id(conn, login_id) if login_id else teacher["login_id"] if teacher else None
    if login_id is None:
        raise LoginRefused("선생님의 아이디를 함께 입력해 주세요.")
    # 다른 곳에서 아이디를 잠가도 열리도록 이 기기의 계정과 확인할 아이디로 센다.
    # 로그인으로 세면, 선생님이 새로 로그인하며 관리자의 비밀번호를 끝없이 짐작할 수 있다.
    teacher_id = _identify(conn, login_id, password, f":check:{account}:{login_id}")
    checked = conn.execute("select role, view_only from teachers where id = %s", (teacher_id,)).fetchone()
    assert checked is not None
    if checked["role"] == "tablet":
        raise LoginRefused("선생님의 아이디로 확인해 주세요.")
    if checked["view_only"]:
        raise LoginRefused(VIEW_ONLY)
    start_check(conn, token, teacher_id)
    return teacher_id


def tablet_account(conn: Conn, token: str) -> int:
    """태블릿 화면인 기기의 계정. 등록한 태블릿이거나 학생용 화면을 연 선생님."""
    row = conn.execute(
        """select t.id from sessions s join teachers t on t.id = s.teacher_id
           where s.token_hash = %s and (s.student_screen or t.role = 'tablet')""",
        (digest(token),),
    ).fetchone()
    if row is None:
        raise LoginRefused("태블릿 화면에서만 사용할 수 있습니다.")
    return int(row["id"])


def start_check(conn: Conn, token: str, checker_id: int) -> None:
    conn.execute(
        "update sessions set check_by = %s, check_until = now() + make_interval(mins => %s) where token_hash = %s",
        (checker_id, CHECK_MINUTES, digest(token)),
    )


def checker(conn: Conn, token: str) -> int | None:
    """이 태블릿의 인원 확인을 연 계정. 공용 비밀번호로 열었으면 등록한 태블릿일 수 있다. 닫혀 있으면 None."""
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
