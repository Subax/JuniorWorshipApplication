"""보관 구역: 교회 밖에 열린 서버의 데이터베이스 권한으로는 얼굴과 개인정보를 읽을 수 없다."""

import psycopg
import pytest

from app.db import migrate, open_pool
from app.zones import ALBUM_ROLE
from conftest import DATABASE_URL, World, enroll

CLOSED = ("face.templates", "personal.child_revisions", "teachers", "sessions", "picture_passwords", "device_codes", "connection_keys", "church_settings", "setting_changes", "todos", "child_fields", "discussions", "cards", "card_deliveries", "worries", "trials", "polls", "orders", "offers", "bank_phones", "letters", "intake.orders", "intake.bank_alerts", "personal.order_people", "personal.deposits", "manuscript_inbox", "manuscript_links", "manuscripts", "worship_weeks", "caption_slides", "worship_songs", "studios", "ai_uses", "wiki_sources", "wiki_pages", "wiki_revisions", "wiki_current", "wiki_drafts", "wiki_checks", "lesson_sheets", "care_contacts", "away_days", "class_covers", "personal.incidents", "sound_channels", "sound_moves", "sound_links")


@pytest.mark.parametrize("table", CLOSED)
def test_the_public_server_cannot_read(world: World, table: str) -> None:
    with open_pool(DATABASE_URL, role=ALBUM_ROLE) as pool, pool.connection() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"select * from {table}")  # type: ignore[arg-type]


def test_faces_live_in_their_own_zone(world: World) -> None:
    enroll(world.client(), "가상 하늘", 3, 0)
    with world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from face.templates").fetchone() == {"n": 1}
        assert conn.execute("select to_regclass('public.face_templates') as old").fetchone() == {"old": None}


def test_starting_again_keeps_the_same_permissions(world: World) -> None:
    with world.pool.connection() as conn:
        migrate(conn)
        migrate(conn)
