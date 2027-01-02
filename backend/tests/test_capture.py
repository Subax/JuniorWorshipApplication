"""카메라로 얼굴 등록하기. 가상 인물의 장면을 서버에 이어서 보낸다."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import capture
from app.api import create_app
from app.config import FaceThresholds
from conftest import FakeLinks, World, enroll
from face_help import ROUND, begin, film, frame, identify, jpeg, register, scene, send, shot

LIMITS = FaceThresholds(auto=0.5, ask=0.36, margin=0.06, template_days=365)
ALL = capture.POSES


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(capture, "GAP_S", 0)


def child(client, name: str, hair: int | None = None, poses: tuple[str, ...] = ALL) -> int:  # type: ignore[no-untyped-def]
    made = client.post("/api/students", json={"name": name, "grade": 3, "consent_signed_on": "2026-12-01"}).json()["id"]
    client.put(f"/api/students/{made}/consents/face", json={"signed_on": "2026-12-01"})
    if hair is not None:
        register(client, made, hair, poses)
    return int(made)


def templates(world: World, student_id: int) -> list[str]:
    with world.pool.connection() as conn:
        rows = conn.execute("select pose from face.templates where student_id = %s order by id", (student_id,)).fetchall()
    return [row["pose"] for row in rows]


def of(client, student_id: int) -> dict:  # type: ignore[no-untyped-def, type-arg]
    return next(row for row in client.get("/api/students").json() if row["id"] == student_id)


def test_turning_the_head_once_registers_the_face(world: World) -> None:
    admin, tablet = world.client(), world.client("tablet", role="tablet")
    sky = child(admin, "가상 하늘")
    path = begin(admin, sky)
    first = send(admin, path, frame(0))
    assert first == {"say": "good", "have": dict.fromkeys(ROUND, 0) | {"front": 1}}
    assert film(admin, path, 0)["have"] == dict.fromkeys(ROUND, 1) | {"front": 2}
    assert admin.post(f"{path}/finish", json={}).json() == {"result": "saved", "again": []}
    # 여덟 방향은 다섯 방향으로 묶어 저장한다. 똑같은 순간은 하나만 남는다.
    assert templates(world, sky) == list(ALL)
    assert (of(admin, sky)["faces"], of(admin, sky)["face_again"]) == (5, [])
    assert identify(tablet, *[frame(0)] * 3)["student"] == {"id": sky, "name": "가상 하늘"}
    assert admin.post(f"{path}/finish", json={}).status_code == 409


def test_the_front_comes_first_and_every_problem_is_told(world: World) -> None:
    admin = world.client()
    path = begin(admin, child(admin, "가상 하늘"))

    def say(photo: bytes, side: str = "front") -> str:
        return str(send(admin, path, photo, side)["say"])

    assert say(frame(0, pose="left"), "left") == "next"
    assert say(frame(0, pose="left")) == "turned"
    assert say(frame()) == "nobody"
    assert say(frame(0, 1)) == "many"
    assert say(frame(0, radius=60)) == "closer"
    assert say(frame(0, blur=5)) == "moving"
    assert say(frame(0, turn=0.5)) == "turned"
    assert send(admin, path, frame(0))["have"]["front"] == 1
    assert say(jpeg(scene(0).rotate(35, center=(320, 300), fillcolor=(190, 230, 190)))) == "tilt"


def test_starting_needs_a_better_fit_than_going_on(world: World) -> None:
    """버튼 없이 시작하므로 동그라미에 맞기 전에는 모으지 않는다. 시작한 뒤에는 고개를 돌리며 조금 벗어나도 된다."""
    admin = world.client()
    path = begin(admin, child(admin, "가상 하늘"))
    loose = frame(0, at=(220, 300), radius=90)
    assert send(admin, path, loose)["say"] == "closer"
    assert send(admin, path, frame(0))["say"] == "good"
    assert send(admin, path, loose)["say"] == "good"


def test_a_child_who_cannot_look_up_still_finishes(world: World) -> None:
    """여덟 방향 중 다섯이면 한 바퀴이다. 저장한 뒤에 재촬영을 권하지도 않는다."""
    for number, hard in enumerate((("up", "up_left", "up_right"), ("left", "right"), ("up_right", "down_left"), ("left", "up_left"))):
        admin = world.client()
        sky = child(admin, f"가상 하늘{number}")
        path = begin(admin, sky)
        film(admin, path, number, tuple(side for side in ROUND if side not in hard))
        assert admin.post(f"{path}/finish", json={}).json() == {"result": "saved", "again": []}, hard


def test_a_flat_picture_turned_around_is_not_saved(world: World) -> None:
    """화면이 보낸 방향만 믿지 않는다. 코의 위치가 그대로이면 사진을 비춘 것일 수 있다."""
    admin = world.client()
    path = begin(admin, child(admin, "가상 하늘"))
    for side in ("front", *ROUND):
        assert send(admin, path, frame(0), side)["say"] == "good"
    answer = admin.post(f"{path}/finish", json={"partial": True}).json()
    assert (answer["result"], answer["savable"]) == ("more", False)


def test_a_server_without_face_recognition_says_who_can_turn_it_on(world: World) -> None:
    app = create_app(world.settings, world.app_pool, FakeLinks(world.drive, world.events), None)
    signed_in = TestClient(app, cookies=world.client().cookies)
    answer = signed_in.post("/api/students/1/face/captures")
    assert answer.status_code == 503 and "관리자" in answer.json()["detail"]


def test_nothing_is_saved_until_every_direction_is_seen(world: World) -> None:
    admin = world.client()
    sky = child(admin, "가상 하늘")
    path = begin(admin, sky)
    film(admin, path, 0, ("front",))
    answer = admin.post(f"{path}/finish", json={"partial": True}).json()
    # 고개를 돌린 모습이 없으면 납작한 사진일 수 있으므로 모자란 대로도 저장하지 않는다.
    assert (answer["result"], answer["missing"], answer["savable"]) == ("more", ["left", "right", "up", "down"], False)
    film(admin, path, 0, ("left",))
    answer = admin.post(f"{path}/finish", json={}).json()
    assert (answer["result"], answer["missing"], answer["savable"]) == ("more", ["right", "up", "down"], True)
    assert templates(world, sky) == []


def test_a_partial_capture_is_kept_with_a_recommendation(world: World) -> None:
    admin = world.client()
    sky = child(admin, "가상 하늘")
    path = begin(admin, sky)
    film(admin, path, 0, ("front", "left", "right"))
    assert admin.post(f"{path}/finish", json={"partial": True}).json() == {"result": "saved", "again": ["poses"]}
    assert of(admin, sky)["face_again"] == ["poses"]
    # 다시 촬영하면 지난 등록을 새 얼굴로 바꾼다.
    path = begin(admin, sky)
    film(admin, path, 0)
    assert admin.post(f"{path}/finish", json={}).json()["again"] == []
    assert templates(world, sky) == list(ALL)


def test_the_reason_it_failed_is_told(world: World) -> None:
    admin = world.client()
    path = begin(admin, child(admin, "가상 하늘"))
    for _ in range(4):
        send(admin, path, frame(0, blur=5))
    send(admin, path, frame(0))
    assert admin.post(f"{path}/finish", json={}).json()["reasons"] == ["moving"]


def test_another_child_stepping_in_starts_over(world: World) -> None:
    admin = world.client()
    path = begin(admin, child(admin, "가상 하늘"))
    film(admin, path, 0, ("front", "left"))
    answers = [send(admin, path, frame(1, pose="right"), "right") for _ in range(capture.SWITCHED)]
    assert [answer["say"] for answer in answers] == ["next", "next", "other"]
    assert sum(answers[-1]["have"].values()) == 0


def test_a_face_already_registered_to_another_child_needs_a_teacher(world: World) -> None:
    """쌍둥이이거나, 명단에서 아이를 잘못 골랐거나."""
    admin = world.client()
    one, two = child(admin, "가상 하나", 5), child(admin, "가상 두리")
    path = begin(admin, two)
    film(admin, path, 5)
    assert admin.post(f"{path}/finish", json={}).json() == {"result": "alike", "others": [{"id": one, "name": "가상 하나"}]}
    assert templates(world, two) == []
    assert admin.post(f"{path}/finish", json={"sure": True}).json()["result"] == "saved"
    with world.pool.connection() as conn:
        [seen] = conn.execute("select children from audit.access_log where action = '닮은 얼굴 조회'").fetchall()
    assert seen["children"] == [one]


def test_a_new_face_unlike_the_old_one_needs_a_teacher(world: World) -> None:
    admin = world.client()
    sky = child(admin, "가상 하늘", 0)
    path = begin(admin, sky)
    film(admin, path, 1)
    assert admin.post(f"{path}/finish", json={}).json() == {"result": "different"}
    assert admin.post(f"{path}/finish", json={"sure": True}).json()["result"] == "saved"


def test_consent_is_checked_at_every_step(world: World) -> None:
    admin = world.client()
    made = admin.post("/api/students", json={"name": "가상 하늘", "grade": 3, "consent_signed_on": "2026-12-01"}).json()["id"]
    assert admin.post(f"/api/students/{made}/face/captures").status_code == 409
    sky = child(admin, "가상 바다")
    path = begin(admin, sky)
    film(admin, path, 0)
    admin.delete(f"/api/students/{sky}/consents/face")
    assert admin.post(f"{path}/finish", json={}).status_code == 409
    assert admin.post(f"{path}/frames", files={"photo": ("f.jpg", frame(0), "image/jpeg")}, data={"side": "front"}).status_code == 409
    assert templates(world, sky) == []


def test_a_capture_belongs_to_one_teacher_and_one_child(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    admin, kim, tablet = world.client(), world.client("kim", "teacher"), world.client("tablet", role="tablet")
    sky, sea = child(admin, "가상 하늘"), child(admin, "가상 바다")
    path = begin(admin, sky)
    photo = {"photo": ("f.jpg", frame(0), "image/jpeg")}
    assert kim.post(f"{path}/frames", files=photo, data={"side": "front"}).status_code == 409
    assert tablet.post(f"{path}/frames", files=photo, data={"side": "front"}).status_code == 403 == tablet.post(f"/api/students/{sky}/face/captures").status_code
    assert admin.post(path.replace(f"/{sky}/", f"/{sea}/") + "/frames", files=photo, data={"side": "front"}).status_code == 409
    assert world.visitor().post(f"{path}/frames", files=photo, data={"side": "front"}).status_code == 401
    monkeypatch.setattr(capture, "LIFE_S", 0)
    assert "지났습니다" in admin.post(f"{path}/frames", files=photo, data={"side": "front"}).json()["detail"]


def test_the_server_limits_size_speed_and_the_number_of_captures(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = world.client()
    sky = child(admin, "가상 하늘")
    path = begin(admin, sky)
    noise = np.random.default_rng(1).integers(0, 255, 400_000, dtype=np.uint8).tobytes()
    assert admin.post(f"{path}/frames", files={"photo": ("f.jpg", noise, "image/jpeg")}, data={"side": "front"}).status_code == 413
    assert admin.post(f"{path}/frames", files={"photo": ("f.jpg", b"broken", "image/jpeg")}, data={"side": "front"}).status_code == 422
    monkeypatch.setattr(capture, "GAP_S", 60)
    assert send(admin, path, frame(0))["say"] == "wait"
    monkeypatch.setattr(capture, "MOST", 1)
    begin(admin, sky)  # 같은 선생님이 다시 시작하면 앞의 촬영은 사라진다.
    assert world.client("kim", "teacher").post(f"/api/students/{sky}/face/captures").status_code == 409


def test_frames_sent_together_are_counted_one_at_a_time(world: World) -> None:
    admin = world.client()
    path = begin(admin, child(admin, "가상 하늘"))
    with ThreadPoolExecutor(4) as cameras:
        said = [answer["say"] for answer in cameras.map(lambda _: send(admin, path, frame(0)), range(8))]
    assert set(said) <= {"good", "next", "wait"} and said.count("good") <= capture.NEED["front"]


def test_pictures_are_never_written_to_the_disk(world: World) -> None:
    admin = world.client()
    path = begin(admin, child(admin, "가상 하늘"))
    film(admin, path, 0)
    admin.post(f"{path}/finish", json={})
    assert [file for file in world.settings.data_dir.rglob("*") if file.is_file()] == []


# 재촬영을 권하는 까닭


def test_an_old_registration_and_a_single_photo_are_recommended_again(world: World) -> None:
    admin = world.client()
    sky, sea = child(admin, "가상 하늘", 0), child(admin, "가상 바다", 1)
    assert of(admin, sky)["face_again"] == []
    with world.pool.connection() as conn:
        conn.execute("update face.templates set expires_on = current_date + 20 where student_id = %s", (sky,))
        # 예전 방식으로 사진 한 장만 올린 등록.
        conn.execute("delete from face.templates where student_id = %s and pose <> 'front'", (sea,))
        conn.execute("update face.templates set pose = null where student_id = %s", (sea,))
    assert (of(admin, sky)["face_again"], of(admin, sea)["face_again"]) == (["old"], ["poses"])


def test_a_child_often_named_wrongly_is_recommended_again(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "가상 하늘", 3, hair=0)
    register(admin, sky, 0, ALL)
    for number in range(4):
        world.drive.put("261220", f"p{number}", frame(0))
    world.sync()
    for photo_id in (1, 2, 3):
        assert of(admin, sky)["face_again"] == []
        admin.post(f"/api/photos/{photo_id}/people", json={"student_id": sky, "present": False})
    assert of(admin, sky)["face_again"] == ["wrong"]
    register(admin, sky, 0, ALL)  # 새로 등록하면 그전에 틀린 것은 세지 않는다.
    assert of(admin, sky)["face_again"] == []


# 모은 장면 고르기


def test_a_stray_frame_is_thrown_away() -> None:
    good = [shot(pose, 1, 0.1 * number, 0) for number, pose in enumerate(ALL)]
    stray = shot("left", 0, 0, 1)
    assert capture.steady([*good, stray]) == good
    assert capture.steady([]) == []


def test_frames_that_do_not_agree_are_not_saved() -> None:
    assert capture.steady([shot("front", 1, 0, 0), shot("left", 0, 1, 0), shot("right", 0, 0, 1)]) == []


def test_only_a_few_different_moments_are_kept() -> None:
    shots = [shot(pose, 1, 0.3 * (number % 4), 0.5 * (number % 3)) for number, pose in enumerate([*ALL, *ALL, "front"])]
    kept = capture.varied(shots)
    assert len(kept) == capture.KEEP and {pose for pose, _ in kept} == set(ALL)
    assert len(capture.varied([shot("front", 1, 0), shot("front", 1, 0.01)])) == 1


def test_lookalikes_are_children_the_tablet_would_confuse() -> None:
    mine = [shot("front", 1, 0, 0), shot("left", 1, 0.2, 0), shot("right", 1, 0, 0.2)]
    twin, cousin, stranger = [shot("front", 1, 0.3, 0).vector], [shot("front", 0.4, 1, 0).vector], [shot("front", 0, 0, 1).vector]
    assert capture.lookalikes(mine, {1: twin, 2: cousin, 3: stranger}, LIMITS) == [1]
