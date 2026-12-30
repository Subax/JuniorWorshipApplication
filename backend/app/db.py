import hmac
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from app import zones

MIGRATIONS = Path(__file__).parent / "migrations"

Conn = psycopg.Connection[DictRow]
Row = dict[str, Any]


def open_pool(database_url: str, role: str | None = None, key: str = "") -> ConnectionPool[Conn]:
    """role을 주면 그 역할의 권한만 가진 계정으로 접속한다. 표의 주인으로 접속해 권한만 낮추면, SQL로 원래 권한을 되찾을 수 있다."""
    return ConnectionPool(
        role_url(database_url, role, key) if role else database_url,
        connection_class=psycopg.Connection[DictRow],
        kwargs={"row_factory": dict_row, "options": "-c timezone=Asia/Seoul"},
        min_size=1,
        max_size=10,
        check=ConnectionPool.check_connection,  # 데이터베이스가 다시 시작된 뒤의 첫 요청이 끊긴 연결로 실패하지 않게 한다.
        open=True,
    )


def role_url(database_url: str, role: str, key: str) -> str:
    """role의 권한만 가진 계정을 만들고 그 계정의 접속 주소를 돌려준다."""
    return make_conninfo(database_url, **_account(database_url, role, key))


def _account(database_url: str, role: str, key: str) -> dict[str, str]:
    """이 데이터베이스에서 role로 접속할 계정. 비밀번호는 저장하지 않고 설정 파일의 열쇠에서 만든다.

    켤 때마다 새로 정하면, 같은 서버를 한 번 더 시작했을 때 실행 중인 서버의 새 접속이 거절된다.
    """
    if not key:
        raise ValueError("역할로 접속하려면 열쇠가 필요합니다.")
    with psycopg.connect(database_url) as conn:
        user = f"{role}_{conn.info.dbname}"[:63]
        password = hmac.new(key.encode(), f"database:{user}".encode(), "sha256").hexdigest()
        hidden = conn.pgconn.encrypt_password(password.encode(), user.encode(), b"scram-sha-256").decode()
        # 같은 계정을 두 서버가 동시에 만들지 않게 한다.
        conn.execute("select pg_advisory_xact_lock(7312)")
        if conn.execute("select 1 from pg_roles where rolname = %s", (user,)).fetchone() is None:
            conn.execute(sql.SQL("create role {} login in role {}").format(sql.Identifier(user), sql.Identifier(role)))
        conn.execute(sql.SQL("alter role {} login password {}").format(sql.Identifier(user), sql.Literal(hidden)))
    return {"user": user, "password": password}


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
