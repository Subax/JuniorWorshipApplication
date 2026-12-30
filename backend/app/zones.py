"""데이터베이스 권한의 구역. 서버마다 할 수 있는 일을 여기에 모은다."""

from typing import Any, LiteralString

import psycopg

ALBUM_ROLE = "jw_album"
"""보호자 앨범의 역할. 데이터베이스 서버 전체에서 하나이므로 백업에 들어가지 않는다."""
ORDER_ROLE = "jw_orders"
"""신청 화면과 입금 알림의 역할. 외부 접수함에 넣기만 하고 접수된 내용은 읽지 못한다."""

APP_ROLE = "jw_app"
"""업무 서버의 역할. 자료는 모두 다루지만, 접속과 열람 기록은 적기만 하고 읽거나 고치지 못한다."""
APP_SCHEMAS: tuple[LiteralString, ...] = ("public", "personal", "face", "intake")

GRANTS: dict[LiteralString, tuple[LiteralString, ...]] = {
    ALBUM_ROLE: (
        "select on shown_settings, church_pictures, activities, shown_photos, tagged_people, photos, photo_people, album_photos",
        "select (id, name) on students",
        "select, update on albums",
        "select, insert on album_sessions",
        "usage on schema audit",
        "execute on function audit.record(bigint, text, text, bigint[], boolean)",
        "insert on manuscript_inbox",
    ),
    ORDER_ROLE: (
        "select on shown_settings, shown_account, offer_states, order_status, bank_codes, bank_keys, shown_events, shown_meals",
        "insert on intake.orders, intake.order_changes, intake.bank_links, intake.bank_alerts",
        "execute on function intake.count_request(bytea, int, int), intake.may_order(bigint, text)",
    ),
    APP_ROLE: (
        *(
            f"{right} in schema {schema}"
            for schema in APP_SCHEMAS
            for right in ("select, insert, update, delete on all tables", "usage on all sequences", "execute on all functions")
        ),
        *(f"usage on schema {schema}" for schema in (*APP_SCHEMAS, "audit")),
        "execute on function audit.record(bigint, text, text, bigint[], boolean), audit.withdrawn_at(text, bigint)",
    ),
}


def apply(conn: psycopg.Connection[Any]) -> None:
    """앱이 시작할 때마다 같은 상태로 맞춘다. 새 맥에 복원한 뒤에도 권한이 다시 생긴다."""
    for role, grants in GRANTS.items():
        conn.execute(
            f"""do $$ begin
                  if not exists (select from pg_roles where rolname = '{role}') then create role {role} nologin; end if;
                exception when duplicate_object or unique_violation then null; -- 다른 데이터베이스의 앱이 방금 만들었다.
                end $$"""
        )
        conn.execute(f"revoke all on all tables in schema public, intake, audit from {role}")
        conn.execute(f"revoke all on all functions in schema intake, audit from public, {role}")
        conn.execute(f"grant usage on schema public to {role}")
        for grant in grants:
            conn.execute(f"grant {grant} to {role}")
    conn.execute(f"grant usage on schema intake to {ORDER_ROLE}")
