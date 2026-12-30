from collections.abc import Iterable
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from app import zones

MIGRATIONS = Path(__file__).parent / "migrations"

Conn = psycopg.Connection[DictRow]
Row = dict[str, Any]


def open_pool(database_url: str, role: str | None = None) -> ConnectionPool[Conn]:
    """role을 주면 그 역할의 권한만 쓰는 연결을 연다."""
    options = "-c timezone=Asia/Seoul" + (f" -c role={role}" if role else "")
    return ConnectionPool(
        database_url,
        connection_class=psycopg.Connection[DictRow],
        kwargs={"row_factory": dict_row, "options": options},
        min_size=1,
        max_size=10,
        open=True,
    )


def migrate(conn: Conn) -> None:
    with conn.transaction():
        conn.execute("select pg_advisory_xact_lock(7311)")
        conn.execute("create table if not exists schema_versions (name text primary key)")
        done = {row["name"] for row in conn.execute("select name from schema_versions")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name not in done:
                conn.execute(path.read_bytes())
                conn.execute("insert into schema_versions values (%s)", (path.name,))
        zones.apply(conn)


def log_access(conn: Conn, teacher_id: int | None, action: str, target: str = "", children: Iterable[int] = ()) -> None:
    """바꾼 일의 기록. 이름은 쓰지 않고 번호만 남긴다."""
    _record(conn, teacher_id, action, target, children, once=False)


def log_view(conn: Conn, teacher_id: int, what: str, children: Iterable[int], target: str = "") -> None:
    """아이의 개인정보를 읽은 기록. 답을 보내기 전에 저장되며, 저장하지 못하면 답도 보내지 않는다.

    스스로 새로 고치는 화면이 기록을 채우지 않도록 1분 안의 같은 열람은 하나로 모은다.
    """
    _record(conn, teacher_id, what, target, children, once=True)


def _record(conn: Conn, teacher_id: int | None, action: str, target: str, children: Iterable[int], once: bool) -> None:
    """앱의 역할은 이 함수로 적기만 하고 읽지 못한다. 읽는 방법은 맥에서 실행하는 app/access_report.py뿐이다."""
    conn.execute("select audit.record(%s, %s, %s, %s::bigint[], %s)", (teacher_id, action, target, sorted(set(children)), once))
