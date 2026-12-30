"""입금 알림을 전달하는 휴대폰. 휴대폰마다 다른 열쇠를 쓰며, 열쇠와 연결 코드는 해시로만 저장한다."""

import secrets
from datetime import timedelta

from app.auth import digest
from app.db import Conn, Row

CODE_MINUTES = 10
SILENT = timedelta(hours=26)
"""하루 한 번 오는 연결 확인 신호가 조금 늦어져도 바로 알리지 않는다."""


def add(conn: Conn, name: str) -> int:
    row = conn.execute("insert into bank_phones (name) values (%s) returning id", (name,)).fetchone()
    assert row is not None
    return int(row["id"])


def new_code(conn: Conn, phone_id: int) -> str:
    """휴대폰에 입력할 연결 코드. 다시 연결하면 이전 열쇠는 사용할 수 없다."""
    code = f"{secrets.randbelow(10**8):08}"
    conn.execute(
        "update bank_phones set code_hash = %s, code_expires_at = now() + make_interval(mins => %s) where id = %s",
        (digest(code), CODE_MINUTES, phone_id),
    )
    return code


def exists(conn: Conn, phone_id: int) -> bool:
    return conn.execute("select 1 from bank_phones where id = %s", (phone_id,)).fetchone() is not None


def listed(conn: Conn) -> list[Row]:
    return conn.execute(
        """select id, name, key_hash is not null as connected, linked_at, seen_at,
                  key_hash is not null and seen_at < now() - %s as silent
           from bank_phones order by id""",
        (SILENT,),
    ).fetchall()


def remove(conn: Conn, phone_id: int) -> None:
    """열쇠를 지우면 그 휴대폰의 알림은 바로 거절된다. 이미 기록한 입금은 남는다."""
    conn.execute("delete from bank_phones where id = %s", (phone_id,))
