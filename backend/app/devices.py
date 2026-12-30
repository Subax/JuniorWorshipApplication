"""교회에 두는 태블릿. 기기마다 tablet 역할의 계정을 만들고, 등록 번호로 한 번만 연결한다."""

import secrets

from app import auth
from app.db import Conn, Row

CODE_MINUTES = 10
GUESSES = ":device-code"
"""등록 번호를 틀린 횟수를 세는 이름."""


def add(conn: Conn, name: str) -> int:
    # 비밀번호로는 들어올 수 없도록 아무도 모르는 값을 넣는다.
    return auth.add_teacher(conn, f"device-{secrets.token_hex(8)}", name, secrets.token_hex(), "tablet", None)


def new_code(conn: Conn, device_id: int) -> str:
    code = f"{secrets.randbelow(10**8):08}"
    conn.execute(
        """insert into device_codes (teacher_id, code_hash, expires_at) values (%s, %s, now() + make_interval(mins => %s))
           on conflict (teacher_id) do update set code_hash = excluded.code_hash, expires_at = excluded.expires_at""",
        (device_id, auth.digest(code), CODE_MINUTES),
    )
    return code


def register(conn: Conn, code: str, address: str) -> str:
    """성공하면 쿠키에 넣을 토큰을 돌려준다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    auth.check_guesses(conn, GUESSES, address)
    row = conn.execute(
        """delete from device_codes c using teachers t
           where c.code_hash = %s and c.expires_at > now() and t.id = c.teacher_id and t.active returning c.teacher_id""",
        (auth.digest(code),),
    ).fetchone()
    if row is None:
        auth.count_guess(conn, GUESSES, address)
        raise auth.LoginRefused("등록 번호가 맞지 않거나 시간이 지났습니다. 새 번호를 받아 다시 입력해 주세요.")
    # 다시 연결하면 이전 연결은 끊는다. 기기 하나에 연결 하나.
    conn.execute("delete from sessions where teacher_id = %s", (row["teacher_id"],))
    return auth.open_session(conn, row["teacher_id"], auth.DEVICE_DAYS)


def connected(conn: Conn) -> list[Row]:
    return conn.execute(
        """select t.id, t.name, count(s.token_hash) > 0 as connected, max(s.seen_at) as seen_at
           from teachers t left join sessions s on s.teacher_id = t.id and s.expires_at > now()
           where t.role = 'tablet' and t.active group by t.id order by t.name, t.id"""
    ).fetchall()


def exists(conn: Conn, device_id: int) -> bool:
    return conn.execute("select 1 from teachers where id = %s and role = 'tablet' and active", (device_id,)).fetchone() is not None


def disconnect(conn: Conn, device_id: int) -> None:
    """기록에 남은 번호가 있으므로 계정은 지우지 않고 사용만 중지한다."""
    conn.execute("update teachers set active = false where id = %s and role = 'tablet'", (device_id,))
    conn.execute("delete from sessions where teacher_id = %s", (device_id,))
    conn.execute("delete from device_codes where teacher_id = %s", (device_id,))
