from datetime import timedelta

import pytest

from app import pictures
from app.deps import Refused, now
from conftest import World

RIGHT, WRONG = [0, 4, 8], [8, 4, 0]


@pytest.fixture
def student(world: World) -> int:
    body = {"name": "하늘", "grade": 3, "consent_signed_on": "2026-12-01"}
    return int(world.client().post("/api/students", json=body).json()["id"])


def test_a_friend_cannot_take_my_talents(world: World, student: int) -> None:
    admin, tablet = world.client(), world.client("tablet", role="tablet")
    other = admin.post("/api/students", json={"name": "바다", "grade": 3, "consent_signed_on": "2026-12-01"}).json()["id"]
    assert admin.put(f"/api/students/{student}/pictures", json={"pictures": RIGHT}).status_code == 200

    def enter(who: int, tapped: list[int] | None):
        return tablet.post("/api/tablet/enter", json={"student_id": who, "pictures": tapped})

    assert enter(student, None).status_code == 403
    assert enter(student, WRONG).status_code == 403
    friend = enter(other, None).json()["ticket"]
    path = f"/api/tablet/talents/{student}"
    assert tablet.get(path, headers={"X-Ticket": friend}).status_code == 403
    assert tablet.post(f"{path}/claim", headers={"X-Ticket": friend}).status_code == 403
    mine = enter(student, RIGHT).json()["ticket"]
    assert tablet.get(path, headers={"X-Ticket": mine}).status_code == 200
    admin.delete(f"/api/students/{student}/pictures")
    assert enter(student, None).status_code == 200


def test_guessing_locks_until_a_teacher_resets(world: World, student: int) -> None:
    with world.pool.connection() as conn:
        pictures.save(conn, student, RIGHT)
        start = now()
        for _ in range(pictures.MAX_FAILURES):
            assert not pictures.check(conn, student, WRONG, start)
        with pytest.raises(Refused):
            pictures.check(conn, student, RIGHT, start)
        assert pictures.check(conn, student, RIGHT, start + pictures.LOCK + timedelta(seconds=1))
        for _ in range(pictures.MAX_FAILURES):
            pictures.check(conn, student, WRONG, start)
        pictures.save(conn, student, RIGHT)
        assert pictures.check(conn, student, RIGHT, start)


@pytest.mark.parametrize("tapped", [[0, 1], [0, 1, 9], [0, 1, 2, 3], [-1, 0, 1]])
def test_only_three_known_pictures_are_accepted(world: World, student: int, tapped: list[int]) -> None:
    assert world.client().put(f"/api/students/{student}/pictures", json={"pictures": tapped}).status_code == 422


def test_students_never_expose_the_pictures(world: World, student: int) -> None:
    admin = world.client()
    admin.put(f"/api/students/{student}/pictures", json={"pictures": RIGHT})
    assert admin.get("/api/students").json()[0]["pictures"] is True
