"""입금 알림을 전달하는 휴대폰. 휴대폰마다 다른 열쇠를 쓰며, 열쇠와 연결 코드는 해시로만 저장한다."""

import secrets
from datetime import datetime, timedelta

from app.auth import digest
from app.db import Conn, Row

CODE_MINUTES = 10
SILENT = timedelta(hours=26)
"""하루 한 번 오는 연결 확인 신호가 조금 늦어져도 바로 알리지 않는다."""
UNREAD_DAYS = 14
"""읽지 못한 알림은 이 기간의 수만 보여 주고, 지난 기록은 지운다."""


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
        """select p.id, p.name, p.key_hash is not null as connected, p.linked_at, p.seen_at,
                  p.key_hash is not null and p.seen_at < now() - %s as silent, u.unread, u.unread_at
           from bank_phones p left join lateral (
             select count(*)::int as unread, max(received_at) as unread_at from bank_unread
             where phone_id = p.id and received_at > now() - make_interval(days => %s)) u on true
           order by p.id""",
        (SILENT, UNREAD_DAYS),
    ).fetchall()


def count_unread(conn: Conn, phone_id: int, at: datetime) -> None:
    """읽지 못한 알림이 온 때만 남긴다. 그사이 연결을 해제한 휴대폰이면 아무 일도 하지 않는다."""
    conn.execute("delete from bank_unread where received_at < now() - make_interval(days => %s)", (UNREAD_DAYS,))
    conn.execute("insert into bank_unread (phone_id, received_at) select id, %s from bank_phones where id = %s", (at, phone_id))


def remove(conn: Conn, phone_id: int) -> None:
    """열쇠를 지우면 그 휴대폰의 알림은 바로 거절된다. 이미 기록한 입금은 남는다."""
    conn.execute("delete from bank_phones where id = %s", (phone_id,))
