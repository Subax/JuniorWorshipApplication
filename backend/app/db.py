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


def log_access(conn: Conn, teacher_id: int | None, action: str, target: str = "") -> None:
    """개인정보 접속 기록. target에는 이름을 쓰지 않고 번호만 남긴다."""
    conn.execute(
        "insert into access_log (teacher_id, action, target) values (%s, %s, %s)",
        (teacher_id, action, target),
    )
