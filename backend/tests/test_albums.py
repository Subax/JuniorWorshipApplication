import io

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from conftest import World, enroll, picture
from demo.faces import HAIR

BOTH = {0: 200, 1: 460, 2: 720}
"""picture()에서 사람이 서는 가로 위치."""


def share(world: World, admin: TestClient, student: int) -> dict:
    photos = [p["id"] for p in admin.get(f"/api/students/{student}/album").json()["photos"]]
    response = admin.post(f"/api/students/{student}/album", json={"photo_ids": photos})
    assert response.status_code == 201, response.text
    return response.json()


def unlocked(world: World, album: dict) -> TestClient:
    guardian = world.guardian()
    assert guardian.post(f"/api/album/{album['token']}/open", json={"pin": album["pin"]}).status_code == 200
    return guardian


def visible(guardian: TestClient, photo_id: int, slot: int, hair: int) -> bool:
    """그 자리에 원래 머리색이 그대로 남아 있는지."""
    image = Image.open(io.BytesIO(guardian.get(f"/api/album/photos/{photo_id}/view.jpg").content))
    pixel = np.array(image.getpixel((BOTH[slot], 215)), dtype=int)
    return bool(np.abs(pixel - np.array(HAIR[hair])).max() < 25)


def test_guardian_sees_only_the_childs_photos(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)
    enroll(admin, "바다", 3, hair=1)
    world.drive.put("261220", "sky", picture(0))
    world.drive.put("261220", "sea", picture(1))
    world.sync()
    guardian = unlocked(world, share(world, admin, sky))
    album = guardian.get("/api/album").json()
    assert album["name"] == "하늘"
    [mine] = album["photos"]
    other = 3 - mine["id"]
    assert guardian.get(f"/api/album/photos/{other}/view.jpg").status_code == 404


def test_strangers_are_blurred_and_consenting_friends_are_not(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)
    sea = enroll(admin, "바다", 3, hair=1)
    world.drive.put("261220", "a", picture(0, 1, 2))
    world.sync()
    guardian = unlocked(world, share(world, admin, sky))
    assert visible(guardian, 1, slot=0, hair=0)
    assert visible(guardian, 1, slot=1, hair=1)
    assert not visible(guardian, 1, slot=2, hair=2)

    admin.delete(f"/api/students/{sea}/consents/photo")
    assert visible(guardian, 1, slot=0, hair=0)
    assert not visible(guardian, 1, slot=1, hair=1)


def test_pin_locks_after_ten_failures(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)
    world.drive.put("261220", "a", picture(0))
    world.sync()
    album = share(world, admin, sky)
    wrong = f"{(int(album['pin']) + 1) % 10_000:04d}"
    guardian = world.guardian()
    codes = [guardian.post(f"/api/album/{album['token']}/open", json={"pin": wrong}).status_code for _ in range(11)]
    assert codes == [401] * 10 + [410]
    assert guardian.post(f"/api/album/{album['token']}/open", json={"pin": album["pin"]}).status_code == 410


def test_album_closes_on_expiry_deletion_and_withdrawn_consent(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)
    world.drive.put("261220", "a", picture(0))
    world.sync()

    first = share(world, admin, sky)
    guardian = unlocked(world, first)
    with world.pool.connection() as conn:
        conn.execute("update albums set expires_at = now()")
    assert guardian.get("/api/album").status_code == 410

    second = share(world, admin, sky)
    guardian = unlocked(world, second)
    admin.delete(f"/api/albums/{second['id']}")
    assert guardian.get("/api/album").status_code == 410

    guardian = unlocked(world, share(world, admin, sky))
    admin.delete(f"/api/students/{sky}/consents/photo")
    assert guardian.get("/api/album").status_code == 410


def test_teacher_correction_removes_the_photo_from_the_album(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)
    world.drive.put("261220", "a", picture(0))
    world.sync()
    guardian = unlocked(world, share(world, admin, sky))
    admin.post("/api/photos/1/people", json={"student_id": sky, "present": False})
    assert guardian.get("/api/album").json()["photos"] == []


def test_unscanned_and_foreign_photos_cannot_be_shared(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)
    world.drive.put("261220", "a", picture(0))
    world.drive.put("261220", "b", picture(2))
    world.sync()
    for photo_ids in ([], [1, 2]):
        assert admin.post(f"/api/students/{sky}/album", json={"photo_ids": photo_ids}).status_code == 409
    guardian = unlocked(world, share(world, admin, sky))
    admin.post("/api/faces/rescan")
    assert guardian.get("/api/album").json()["photos"] == []


def test_public_server_has_no_teacher_features(world: World) -> None:
    admin = world.client()
    guardian = world.guardian()
    guardian.cookies.set("jw_session", admin.cookies["jw_session"])
    for path in ("/api/me", "/api/students", "/api/gallery?by=date", "/api/tablet/students?grade=3"):
        assert guardian.get(path).status_code == 404
    assert guardian.get("/api/album").status_code == 410
    assert guardian.get("/api/church").status_code == 200


def test_rescan_keeps_strangers_blurred_next_to_a_confirmed_child(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)
    world.drive.put("261220", "a", picture(0, 2))
    world.sync()
    admin.post("/api/photos/1/people", json={"student_id": sky, "present": True})
    admin.post("/api/faces/rescan")
    world.sync()
    guardian = unlocked(world, share(world, admin, sky))
    assert visible(guardian, 1, slot=0, hair=0)
    assert not visible(guardian, 1, slot=1, hair=2)
