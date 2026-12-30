from datetime import datetime

import pytest

from app.auth import LoginRefused, identify
from app.sources import KST
from conftest import World
from demo import seed


def test_demo_password_from_environment_replaces_the_known_one(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", "only-hanbyul-knows")
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        for login_id in ("demo", "demo2", "demo3", "tablet"):
            assert identify(conn, login_id, "only-hanbyul-knows", "", None)
            with pytest.raises(LoginRefused):
                identify(conn, login_id, "demo-password", "", None)


def test_the_demo_shows_every_settings_screen(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        for name, first_year, _ in seed.STUDENTS:
            conn.execute(
                "insert into students (name, first_grade_year, consent_signed_on) values (%s, %s, '2026-12-01')", (name, first_year)
            )
        seed.write_documents(conn)
        seed.fill_settings(conn, world.settings.church)
        roles = conn.execute(
            "select t.login_id, array_agg(r.role order by r.role) as roles from teachers t join teacher_roles r on r.teacher_id = t.id group by 1"
        ).fetchall()
    # RUN.md의 표와 같다. 담임만 맡은 계정이 하나 있어야 담임의 화면을 그대로 확인할 수 있다.
    assert {row["login_id"]: row["roles"] for row in roles} == {"demo2": ["homeroom"], "demo3": ["broadcast", "events", "homeroom", "pastor"]}
    admin = world.client()
    assert [student["name"] for student in admin.get("/api/students/archived").json()] == ["가상 별빛"]
    assert not any(admin.get("/api/church").json()["backgrounds"].values()), "가상 자료의 첫 화면은 기본 배경이다"
    assert len(admin.get("/api/child-fields").json()) == 2
    assert admin.get("/api/todos").json()
    assert [kind["last_count"] for kind in admin.get("/api/alert-kinds").json()["kinds"]] == [None, None, 3]


def test_the_demo_has_discussions_at_three_stages(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        seed.fill_settings(conn, world.settings.church)
        seed.fill_discussions(conn, datetime.now(KST))
    talks = world.client().get("/api/discussions").json()
    assert sorted((talk["stage"], talk["finished"]) for talk in talks) == [(2, False), (4, False), (5, True)]


def test_the_demo_has_every_order_and_deposit_state(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        for name, first_year, _ in seed.STUDENTS:
            conn.execute(
                "insert into students (name, first_grade_year, consent_signed_on) values (%s, %s, '2026-12-01')", (name, first_year)
            )
        seed.write_documents(conn)
        seed.fill_settings(conn, world.settings.church)
        seed.fill_orders(conn, world.settings.church, datetime.now(KST))
    admin = world.client()
    offers = admin.get("/api/orders/offers").json()["offers"]
    assert [offer["state"] for offer in offers] == ["draft", "open", "closed"]
    this = admin.get(f"/api/orders/offers/{offers[1]['id']}").json()
    assert {order["state"] for order in this["orders"]} == {"waiting", "paid", "cancelled"}
    assert any(order["suggestion"] for order in this["orders"])
    assert {row["state"] for row in admin.get("/api/orders/deposits?everything=true").json()} == {"auto", "person", "none", "open"}
    assert {row["state"] for row in admin.get("/api/orders/letters").json()} == {"draft", "waiting", "sent", "failed", "unsure"}
    assert admin.get(f"/api/orders/offers/{offers[2]['id']}").json()["summary"]["handed"] == 4


def test_the_demo_has_the_calendar_of_2027(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        seed.fill_calendar(conn)
        seed.fill_calendar(conn)
    items = world.client().get("/api/calendar?year=2027").json()["items"]
    assert [item["starts_on"] for item in items if item["title"] == "고학년 여름 수련회"] == ["2027-08-08"]


def test_the_demo_has_three_worship_weeks(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        seed.fill_settings(conn, world.settings.church)
        seed.fill_captions(conn, world.settings.church, datetime.now(KST).date())
    weeks = world.client().get("/api/captions").json()["weeks"]
    assert [week["state"] for week in weeks] == ["draft", "review", "ready"]


def test_the_demo_has_an_open_camp_and_a_finished_one(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        for name, first_year, _ in seed.STUDENTS:
            conn.execute(
                "insert into students (name, first_grade_year, consent_signed_on) values (%s, %s, '2026-12-01')", (name, first_year)
            )
        seed.write_documents(conn)
        seed.fill_settings(conn, world.settings.church)
        seed.fill_orders(conn, world.settings.church, datetime.now(KST))
        seed.fill_events(conn, world.settings.church, datetime.now(KST))
    admin = world.client()
    winter, summer = (event["id"] for event in admin.get("/api/events").json()["events"])
    rows = admin.get(f"/api/events/{winter}/applications").json()["applications"]
    assert {row["state"] for row in rows} == {"paid", "waiting", "cancelled", "offered", "queued"}
    assert admin.get(f"/api/events/{winter}/rooms/room").json()["rooms"]
    record = admin.get(f"/api/events/{summer}/record").json()
    assert record["people"] == {"children": 6, "teachers": 3} and len(record["reviews"]) == 3
    assert record["cost"]["income"] == 240_000 and record["cost"]["spent"] == 223_500
    assert all(meal["locked"] for meal in admin.get(f"/api/events/{summer}/meals").json()["meals"])


def test_the_demo_has_wiki_pages(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        seed.fill_settings(conn, world.settings.church)
        seed.fill_wiki(conn)
    admin = world.client()
    contents = {each["kind"]: [page["title"] for page in each["pages"]] for each in admin.get("/api/wiki").json()["contents"]}
    assert contents["event"] == ["2026 가상 겨울캠프", "2025 가상 달란트시장"] and len(contents["idea"]) == 2
    similar = admin.get("/api/wiki/similar", params={"name": "겨울캠프"}).json()
    assert len(similar["lessons"]) == 3 and "여분 담요" in [each["text"] for each in similar["supplies"]]


def test_the_demo_has_care_cover_safety_and_sound(world: World) -> None:
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        for name, first_year, _ in seed.STUDENTS:
            conn.execute(
                "insert into students (name, first_grade_year, consent_signed_on) values (%s, %s, '2026-12-01')", (name, first_year)
            )
        seed.write_documents(conn)
        seed.fill_settings(conn, world.settings.church)
        seed.fill_extra(conn, world.settings.church, datetime.now(KST))
    admin = world.client()
    care = admin.get("/api/care").json()
    assert [[child["name"] for child in care[kind]] for kind in ("absences", "unclear", "birthdays")] == [["가상 이슬"], ["가상 두리"], ["가상 바다"]]
    assert admin.get("/api/cover").json()["requests"] and admin.get("/api/weekly").json()["attendance"]
    cards = [admin.get(f"/api/safety/cards/{child['id']}").json() for child in admin.get("/api/safety/cards").json()]
    [contacts] = [card["emergency_contacts"] for card in cards if card["emergency_contacts"]]
    assert len(contacts) == 2 and len(admin.get("/api/sound").json()["scenes"]) == 5
