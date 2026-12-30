from datetime import datetime

import pytest

from app.auth import LoginRefused, log_in
from app.sources import KST
from conftest import World
from demo import seed


def test_demo_password_from_environment_replaces_the_known_one(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", "only-hanbyul-knows")
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        for login_id in ("demo", "demo2", "demo3", "tablet"):
            assert log_in(conn, login_id, "only-hanbyul-knows")
            with pytest.raises(LoginRefused):
                log_in(conn, login_id, "demo-password")


def test_the_demo_shows_every_settings_screen(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        for name, first_year, _ in seed.STUDENTS:
            conn.execute(
                "insert into students (name, first_grade_year, consent_signed_on) values (%s, %s, '2026-12-01')", (name, first_year)
            )
        seed.write_documents(conn)
        seed.fill_settings(conn, world.settings.church)
    admin = world.client()
    assert [student["name"] for student in admin.get("/api/students/archived").json()] == ["가상 별빛"]
    assert admin.get("/api/church").json()["backgrounds"]["login"]
    assert len(admin.get("/api/child-fields").json()) == 2
    assert admin.get("/api/todos").json()


def test_the_demo_has_discussions_at_three_stages(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        seed.fill_settings(conn, world.settings.church)
        seed.fill_discussions(conn, datetime.now(KST))
    talks = world.client().get("/api/discussions").json()
    assert sorted((talk["stage"], talk["finished"]) for talk in talks) == [(2, False), (4, False), (5, True)]
