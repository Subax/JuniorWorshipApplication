"""데이터베이스 권한의 구역. 교회 밖에 열린 서버가 읽을 수 있는 표를 여기에 모은다."""

from typing import Any, LiteralString

import psycopg

ALBUM_ROLE = "jw_album"
"""보호자 앨범 서버의 역할. 데이터베이스 서버 전체에서 하나이므로 백업에 들어가지 않는다."""

ALBUM_GRANTS: tuple[LiteralString, ...] = (
    "select on shown_settings, church_pictures, activities, shown_photos, tagged_people, photos, photo_people, album_photos",
    "select (id, name) on students",
    "select, update on albums",
    "select, insert on album_sessions",
    "insert on access_log",
)


def apply(conn: psycopg.Connection[Any]) -> None:
    """앱이 시작할 때마다 같은 상태로 맞춘다. 새 맥에 복원한 뒤에도 권한이 다시 생긴다."""
    conn.execute(
        f"""do $$ begin
              if not exists (select from pg_roles where rolname = '{ALBUM_ROLE}') then create role {ALBUM_ROLE} nologin; end if;
            end $$"""
    )
    conn.execute(f"revoke all on all tables in schema public from {ALBUM_ROLE}")
    conn.execute(f"grant usage on schema public to {ALBUM_ROLE}")
    for grant in ALBUM_GRANTS:
        conn.execute(f"grant {grant} to {ALBUM_ROLE}")
