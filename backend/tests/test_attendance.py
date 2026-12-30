from datetime import datetime, time

import pytest

from app.attendance import arrive
from app.sources import KST
from conftest import World

START = time(11)


def sheet(client, day: str) -> dict[str, str | None]:
    return {row["name"]: row["state"] for row in client.get("/api/attendance", params={"held_on": day}).json()}


def new_student(client, name: str = "하늘", grade: int = 3) -> int:
    return client.post("/api/students", json={"name": name, "grade": grade, "consent_signed_on": "2026-12-01"}).json()["id"]


@pytest.mark.parametrize(("clock", "late"), [((10, 59), False), ((11, 0), False), ((11, 1), True)])
def test_late_after_worship_starts(world: World, clock: tuple[int, int], late: bool) -> None:
    student = new_student(world.client())
    with world.pool.connection() as conn:
        assert arrive(conn, student, datetime(2026, 12, 20, *clock, tzinfo=KST), START) is late


def test_first_arrival_counts(world: World) -> None:
    student = new_student(world.client())
    with world.pool.connection() as conn:
        arrive(conn, student, datetime(2026, 12, 20, 10, 50, tzinfo=KST), START)
        assert arrive(conn, student, datetime(2026, 12, 20, 11, 30, tzinfo=KST), START) is False


def test_teacher_corrects_the_sheet(world: World) -> None:
    admin = world.client()
    student = new_student(admin)
    new_student(admin, "바다")
    path = f"/api/attendance/{student}"
    admin.put(path, json={"held_on": "2026-12-20", "state": "on_time"})
    admin.put(path, json={"held_on": "2026-12-20", "state": "late"})
    assert sheet(admin, "2026-12-20") == {"바다": None, "하늘": "late"}
    admin.put(path, json={"held_on": "2026-12-20", "state": None})
    assert sheet(admin, "2026-12-20") == {"바다": None, "하늘": None}


def test_tablet_account_reaches_only_the_tablet_screens(world: World) -> None:
    admin = world.client()
    student = new_student(admin)
    tablet = world.client("tablet", role="tablet")
    assert tablet.get("/api/tablet/students?grade=3").json() == [{"id": student, "name": "하늘", "pictures": False}]
    ticket = tablet.post("/api/tablet/enter", json={"student_id": student}).json()["ticket"]
    arrive = {"url": "/api/tablet/arrive", "json": {"student_id": student}}
    assert tablet.post(**arrive).status_code == 403
    assert tablet.post(**arrive, headers={"X-Ticket": ticket}).status_code == 200
    assert tablet.post("/api/tablet/enter", json={"student_id": 999}).status_code == 404
    for path in ("/api/students", "/api/talents", "/api/gallery?by=date", "/api/attendance?held_on=2026-12-20"):
        assert tablet.get(path).status_code == 403


def test_registration_needs_a_signed_consent(world: World) -> None:
    admin = world.client()
    assert admin.post("/api/students", json={"name": "하늘", "grade": 3}).status_code == 422


def test_absent_differs_from_not_yet_entered(world: World) -> None:
    admin = world.client()
    student = new_student(admin)
    new_student(admin, "바다")
    path, day = f"/api/attendance/{student}", "2026-12-20"
    for state in ("on_time", "absent"):
        admin.put(path, json={"held_on": day, "state": state})
        assert sheet(admin, day) == {"바다": None, "하늘": state}
    with world.pool.connection() as conn:
        assert arrive(conn, student, datetime(2026, 12, 20, 10, 50, tzinfo=KST), START) is False
    assert sheet(admin, day)["하늘"] == "on_time"
