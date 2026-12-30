"""보관 구역: 교회 밖에 열린 서버의 데이터베이스 권한으로는 얼굴과 개인정보를 읽을 수 없다."""

import re
from typing import get_args

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient

from app import preferences
from app.db import migrate, open_pool
from app.zones import ALBUM_ROLE, APP_ROLE, ORDER_ROLE
from conftest import DATABASE_KEY, DATABASE_URL, World, enroll

CLOSED = ("face.templates", "personal.child_revisions", "teachers", "sessions", "login_devices", "login_codes", "login_waits", "picture_passwords", "device_codes", "connection_keys", "church_settings", "setting_changes", "todos", "alert_kinds", "alert_sends", "inbox_reads", "child_fields", "discussions", "cards", "card_deliveries", "worries", "trials", "polls", "orders", "offers", "bank_phones", "letters", "intake.orders", "intake.bank_alerts", "intake.request_counts", "personal.order_people", "personal.deposits", "manuscript_inbox", "manuscript_links", "manuscripts", "worship_weeks", "caption_slides", "worship_songs", "studios", "ai_uses", "wiki_sources", "wiki_pages", "wiki_revisions", "wiki_current", "wiki_drafts", "wiki_checks", "lesson_sheets", "care_contacts", "away_days", "class_covers", "personal.incidents", "sound_channels", "sound_moves", "sound_links", "audit.access_log", "tablet_pin", "tablet_pin_failures", "plans", "plan_imports", "calendar_items", "event_steps")


@pytest.mark.parametrize("table", CLOSED)
def test_the_public_server_cannot_read(world: World, table: str) -> None:
    with open_pool(DATABASE_URL, role=ALBUM_ROLE, key=DATABASE_KEY) as pool, pool.connection() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"select * from {table}")  # type: ignore[arg-type]


@pytest.mark.parametrize("role", [ALBUM_ROLE, ORDER_ROLE, APP_ROLE])
def test_a_server_cannot_get_the_owner_back(world: World, role: str) -> None:
    """어느 서버에 원하는 SQL을 넣더라도 표의 주인이나 다른 서버의 권한으로 바꿀 수 없다."""
    with world.pool.connection() as conn:
        [owner] = conn.execute("select current_user as name").fetchall()
    with open_pool(DATABASE_URL, role=role, key=DATABASE_KEY) as pool:
        for query in ("reset role", "set role none", "reset session authorization"):
            with pool.connection() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(query)  # type: ignore[arg-type]
                conn.execute("select * from audit.access_log")
        for other in {owner["name"], ALBUM_ROLE, ORDER_ROLE, APP_ROLE} - {role}:
            with pool.connection() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"set role {other}")  # type: ignore[arg-type]


def test_starting_the_same_server_twice_keeps_the_first_one_working(world: World) -> None:
    with open_pool(DATABASE_URL, role=APP_ROLE, key=DATABASE_KEY) as first:
        with open_pool(DATABASE_URL, role=APP_ROLE, key=DATABASE_KEY):
            pass
        with psycopg.connect(first.conninfo) as again:  # 연결을 새로 바꾸는 때
            assert again.execute("select count(*) from students").fetchone()


def test_requests_work_right_after_the_database_drops_connections(world: World) -> None:
    with open_pool(DATABASE_URL, role=APP_ROLE, key=DATABASE_KEY) as pool:
        for _ in range(3):
            with pool.connection() as conn:
                [mine] = conn.execute("select pg_backend_pid() as pid").fetchall()
            with world.pool.connection() as conn:
                conn.execute("select pg_terminate_backend(%s, 5000)", (mine["pid"],))
        with pool.connection() as conn:
            assert conn.execute("select 1 as one").fetchone() == {"one": 1}


def test_faces_live_in_their_own_zone(world: World) -> None:
    enroll(world.client(), "가상 하늘", 3, 0)
    with world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from face.templates").fetchone() == {"n": 1}
        assert conn.execute("select to_regclass('public.face_templates') as old").fetchone() == {"old": None}


def test_starting_again_keeps_the_same_permissions(world: World) -> None:
    with world.pool.connection() as conn:
        migrate(conn)
        migrate(conn)


def addresses(client: TestClient) -> set[tuple[str, str]]:
    """그 서버의 모든 (방법, 주소)."""
    app = client.app
    assert isinstance(app, FastAPI)
    return {(method, str(route.path)) for route in iter_route_contexts(app.routes) for method in (route.methods or {"?"}) - {"HEAD"}}


OUTSIDE = {
    ("GET", "/api/church"), ("GET", "/api/church/pictures/{picture_id}"),
    ("POST", "/api/album/{token}/open"), ("GET", "/api/album"), ("GET", "/api/album/photos/{photo_id}/{size}.jpg"),
    ("GET", "/api/order-form/{token}"), ("POST", "/api/order-form/{token}"),
    ("GET", "/api/my-order/{receipt}"), ("PUT", "/api/my-order/{receipt}"), ("DELETE", "/api/my-order/{receipt}"),
    ("POST", "/api/my-order/{receipt}/accept"), ("PUT", "/api/my-order/{receipt}/meals"),
    ("POST", "/api/bank/link"), ("POST", "/api/bank/alerts"), ("POST", "/api/bank/signal"),
    ("POST", "/api/manuscript/{token}"),
}
"""교회 밖에 열린 주소의 전부. 여기에 더할 때는 이름, 연락처, 입금자명을 돌려주지 않는지 먼저 확인한다."""


def test_only_the_listed_addresses_are_open_outside(world: World) -> None:
    assert addresses(world.guardian()) == OUTSIDE


def test_no_work_address_answers_outside(world: World) -> None:
    """업무 서버의 모든 주소를 외부 서버에 요청한다. 설정에서 모든 모듈을 켜도 열리지 않는다."""
    admin = world.client()
    assert admin.put("/api/settings/modules", json={"on": sorted(get_args(preferences.Module))}).status_code == 200
    inside, outside = addresses(admin), world.guardian()
    assert len(inside) > 200
    outside.cookies.update(admin.cookies)  # 관리자로 로그인한 쿠키가 있어도 같다.
    shapes = [(method, re.compile(re.sub(r"\{[^}]*\}", "[^/]+", path))) for method, path in OUTSIDE]
    for method, path in sorted(inside):
        asked = re.sub(r"\{[^}]*\}", "1", path)
        if not any(method == known and shape.fullmatch(asked) for known, shape in shapes):
            assert outside.request(method, asked).status_code in (404, 405), f"{method} {path}"


def test_the_roles_outside_can_touch_only_their_own_tables(world: World) -> None:
    query = """select format('%%I.%%I', n.nspname, c.relname) as name, p.kind
               from pg_class c join pg_namespace n on n.oid = c.relnamespace, unnest(array['SELECT', 'INSERT', 'UPDATE', 'DELETE']) p(kind)
               where n.nspname in ('public', 'personal', 'face', 'intake', 'audit') and c.relkind in ('r', 'v', 'm')
                 and (has_table_privilege(%(role)s, c.oid, p.kind)
                      or p.kind <> 'DELETE' and has_any_column_privilege(%(role)s, c.oid, p.kind))"""

    def allowed(role: str) -> dict[str, set[str]]:
        found: dict[str, set[str]] = {}
        with world.pool.connection() as conn:
            for row in conn.execute(query, {"role": role}).fetchall():
                found.setdefault(row["kind"], set()).add(row["name"].removeprefix("public."))
        return found

    with world.pool.connection() as conn:
        functions = {
            role: {
                row["name"]
                for row in conn.execute(
                    """select p.proname as name from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                       where n.nspname in ('public', 'personal', 'face', 'intake', 'audit') and has_schema_privilege(%(role)s, n.oid, 'USAGE')
                         and has_function_privilege(%(role)s, p.oid, 'EXECUTE')""",
                    {"role": role},
                )
            }
            for role in (ORDER_ROLE, ALBUM_ROLE)
        }
    assert functions == {ORDER_ROLE: {"count_request", "may_order"}, ALBUM_ROLE: {"record"}}
    assert allowed(ORDER_ROLE) == {
        "SELECT": {"shown_settings", "shown_account", "offer_states", "order_status", "bank_codes", "bank_keys", "shown_events", "shown_meals"},
        "INSERT": {"intake.orders", "intake.order_changes", "intake.bank_links", "intake.bank_alerts"},
    }
    assert allowed(ALBUM_ROLE) == {
        "SELECT": {
            "shown_settings", "church_pictures", "activities", "shown_photos", "tagged_people", "photos", "photo_people", "album_photos",
            "students", "albums", "album_sessions",
        },
        "INSERT": {"album_sessions", "manuscript_inbox"},
        "UPDATE": {"albums"},
    }
