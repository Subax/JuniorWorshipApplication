import io
from datetime import date

from PIL import Image

from conftest import World, enroll, picture


def counts(client, by: str) -> dict[str, int]:
    return {group["label"]: group["count"] for group in client.get("/api/gallery", params={"by": by}).json()}


def test_every_view_groups_the_same_photos(world: World) -> None:
    admin = world.client(google_email="kim@example.com")
    enroll(admin, "가상하늘", 3, hair=0)
    enroll(admin, "가상바다", 5, hair=1)
    world.drive.put("261220", "a", picture(0, 1), email="kim@example.com", teacher="드라이브 이름")
    world.drive.put("261223_달란트시장", "b", picture(0), teacher="이교사")
    world.drive.put("251224_달란트시장", "c", picture(0), teacher="이교사")
    world.sync()

    dates = admin.get("/api/gallery", params={"by": "date"}).json()
    assert [(g["label"], g["count"]) for g in dates] == [("261223_달란트시장", 1), ("261220", 1), ("251224_달란트시장", 1)]
    assert counts(admin, "year") == {"2026년": 2, "2025년": 1}
    assert counts(admin, "person") == {"가상하늘": 3, "가상바다": 1}
    assert counts(admin, "grade") == {"2학년": 1, "3학년": 2, "5학년": 1}
    assert counts(admin, "uploader") == {"admin 선생님": 1, "이교사": 2}
    assert counts(admin, "activity") == {"달란트시장": 2, "주일예배": 1}


def test_running_twice_changes_nothing(world: World) -> None:
    admin = world.client()
    enroll(admin, "가상하늘", 3, hair=0)
    world.drive.put("261220", "a", picture(0))
    world.sync()
    before = admin.get("/api/photos", params={"by": "date", "key": "261220"}).json()
    world.sync()
    assert admin.get("/api/photos", params={"by": "date", "key": "261220"}).json() == before
    assert len(before) == 1


def test_creates_this_sundays_folder_once(world: World) -> None:
    world.sync(date(2026, 12, 23))
    world.sync(date(2026, 12, 27))
    assert list(world.drive.folders) == ["261227"]


def test_misnamed_folders_and_other_files_are_reported(world: World) -> None:
    admin = world.client()
    world.drive.put("달란트시장", "a", picture(0))
    world.drive.put("261220", "b", picture(0))
    world.drive.put_file("261220", "찬양.mp4")
    world.sync()
    issues = {i["name"]: i["reason"] for i in admin.get("/api/upload").json()["issues"]}
    assert set(issues) == {"달란트시장", "261220/찬양.mp4"}
    assert counts(admin, "date") == {"261220": 1}


def test_renaming_a_folder_moves_its_photos(world: World) -> None:
    admin = world.client()
    world.drive.put("261223_달란트", "a", picture(0))
    world.sync()
    world.drive.folders["261223_달란트시장"] = world.drive.folders.pop("261223_달란트")
    world.sync()
    assert counts(admin, "date") == {"261223_달란트시장": 1}


def test_photo_removed_from_drive_is_hidden_and_can_return(world: World) -> None:
    admin = world.client()
    world.drive.put("261220", "a", picture(0))
    world.sync()
    kept = world.drive.folders["261220"].pop("a")
    world.sync()
    assert counts(admin, "date") == {}
    assert admin.get("/api/photos/1/view.jpg").status_code == 404
    world.drive.folders["261220"]["a"] = kept
    world.sync()
    assert counts(admin, "date") == {"261220": 1}


def test_connection_failure_hides_nothing(world: World) -> None:
    admin = world.client()
    world.drive.put("261220", "a", picture(0))
    world.drive.put("261213", "b", picture(0))
    world.sync()
    world.drive.broken_folder = "261213"
    world.sync()
    assert counts(admin, "date") == {"261220": 1, "261213": 1}
    assert admin.get("/api/upload").json()["sync"]["error"] == "드라이브 연결 실패"


def test_unreadable_photo_stops_after_three_attempts_and_can_be_retried(world: World) -> None:
    admin = world.client()
    world.drive.put("261220", "a", b"not a picture")
    for _ in range(3):
        world.sync()
    assert admin.get("/api/upload").json()["counts"] == {"waiting": 0, "failed": 1}
    world.drive.put("261220", "a", picture(0))
    admin.post("/api/photos/retry-failed")
    world.sync()
    assert counts(admin, "date") == {"261220": 1}


def test_saved_copies_drop_location_data(world: World) -> None:
    admin = world.client()
    exif = Image.Exif()
    exif[0x010E] = "secret-place"
    exif.get_ifd(0x8825)[1] = "N"
    source = picture(0, exif=exif)
    assert b"secret-place" in source
    world.drive.put("261220", "a", source)
    world.sync()
    for size in ("view", "thumb"):
        body = admin.get(f"/api/photos/1/{size}.jpg").content
        assert b"secret-place" not in body
        assert not Image.open(io.BytesIO(body)).getexif()


def test_teacher_decision_survives_a_rescan(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "가상하늘", 3, hair=0)
    sea = enroll(admin, "가상바다", 5, hair=1)
    world.drive.put("261220", "a", picture(0))
    world.sync()
    admin.post("/api/photos/1/people", json={"student_id": sky, "present": False})
    admin.post("/api/photos/1/people", json={"student_id": sea, "present": True})
    admin.post("/api/faces/rescan")
    world.sync()
    assert [p["name"] for p in admin.get("/api/photos/1").json()["people"]] == ["가상바다"]


def test_late_enrollment_finds_older_photos_after_rescan(world: World) -> None:
    admin = world.client()
    world.drive.put("261220", "a", picture(0))
    world.sync()
    assert admin.get("/api/photos/1").json()["unknown_faces"] == 1
    enroll(admin, "가상하늘", 3, hair=0)
    admin.post("/api/faces/rescan")
    world.sync()
    assert counts(admin, "person") == {"가상하늘": 1}


def test_expired_face_is_deleted(world: World) -> None:
    admin = world.client()
    enroll(admin, "가상하늘", 3, hair=0)
    world.sync(date(2028, 1, 9))
    assert admin.get("/api/students").json()[0]["faces"] == 0


def test_lost_copy_is_downloaded_again(world: World) -> None:
    admin = world.client()
    for name in ("a", "b"):
        world.drive.put("261220", name, picture(0))
    world.sync()
    copy = world.settings.data_dir / "photos" / "view" / "2.jpg"
    copy.unlink()
    admin.post("/api/faces/rescan")
    world.sync()
    world.sync()
    assert copy.exists()
    assert counts(admin, "date") == {"261220": 2}
