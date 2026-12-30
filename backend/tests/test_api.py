import hashlib
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import STRONG_SCRYPT, World, enroll, picture
from order_help import open_desk


@pytest.mark.parametrize(
    "path", ["/api/me", "/api/gallery?by=date", "/api/photos?by=date&key=261220", "/api/photos/1", "/api/photos/1/view.jpg", "/api/review", "/api/upload", "/api/students", "/api/teachers",
     "/api/attendance?held_on=2026-12-20", "/api/talents", "/api/tablet/students?grade=3", "/api/tablet/talents/1"]
)
def test_everything_personal_needs_login(world: World, path: str) -> None:
    assert world.visitor().get(path).status_code == 401


def test_repeated_wrong_passwords_lock_the_account(world: World) -> None:
    world.client()
    visitor = world.visitor()
    for _ in range(5):
        assert visitor.post("/api/login", json={"login_id": "admin", "password": "wrong"}).status_code == 401
    locked = visitor.post("/api/login", json={"login_id": "admin", "password": "virtual-password"})
    assert locked.status_code == 401
    assert "잠겼습니다" in locked.json()["detail"]


def test_logout_ends_the_session(world: World) -> None:
    client = world.client()
    token = client.cookies["jw_session"]
    client.post("/api/logout")
    client.cookies.set("jw_session", token)
    assert client.get("/api/me").status_code == 401


def test_face_needs_consent_first(world: World) -> None:
    admin = world.client()
    student = admin.post("/api/students", json={"name": "가상하늘", "grade": 3, "consent_signed_on": "2026-12-01"}).json()["id"]
    face = {"photo": ("f.jpg", picture(0), "image/jpeg")}
    assert admin.post(f"/api/students/{student}/face", files=face).status_code == 409


def test_face_photo_must_show_exactly_one_person(world: World) -> None:
    admin = world.client()
    student = enroll(admin, "가상하늘", 3, hair=0)
    for data in (picture(), picture(0, 1), b"broken"):
        response = admin.post(f"/api/students/{student}/face", files={"photo": ("f.jpg", data, "image/jpeg")})
        assert response.status_code == 422


def test_without_consent_a_student_cannot_be_tagged(world: World) -> None:
    admin = world.client()
    world.drive.put("261220", "a", picture(0))
    world.sync()
    student = admin.post("/api/students", json={"name": "가상하늘", "grade": 3, "consent_signed_on": "2026-12-01"}).json()["id"]
    assert admin.post("/api/photos/1/people", json={"student_id": student, "present": True}).status_code == 409


def test_withdrawing_consent_erases_faces_and_tags(world: World) -> None:
    admin = world.client()
    student = enroll(admin, "가상하늘", 3, hair=0)
    world.drive.put("261220", "a", picture(0))
    world.sync()
    teacher = world.client("park", role="teacher")
    assert teacher.delete(f"/api/students/{student}/consents/photo").status_code == 403
    assert admin.delete(f"/api/students/{student}/consents/photo").status_code == 200
    assert admin.get("/api/gallery?by=person").json() == []
    [row] = admin.get("/api/students").json()
    assert (row["faces"], row["photo_consent"]) == (0, None)


def test_special_activity_folder_is_created_once(world: World) -> None:
    admin = world.client()
    body = {"held_on": "2026-12-23", "name": " 달란트시장 "}
    first = admin.post("/api/activities", json=body)
    assert first.json()["folder_name"] == "261223_달란트시장"
    assert admin.post("/api/activities", json=body).json() == first.json()
    assert list(world.drive.folders) == ["261223_달란트시장"]


def test_activity_name_is_checked(world: World) -> None:
    response = world.client().post("/api/activities", json={"held_on": "2026-12-23", "name": "a/b"})
    assert response.status_code == 422
    assert "활동 이름" in response.json()["detail"]


def test_drive_outage_is_explained_in_korean(world: World) -> None:
    world.drive.offline = True
    response = world.client().post("/api/activities", json={"held_on": "2026-12-23", "name": "캠프"})
    assert (response.status_code, response.json()["detail"]) == (502, "드라이브 연결 실패. 잠시 후 다시 시도해 주세요.")


def test_person_view_is_recorded(world: World) -> None:
    teacher = world.client("park", role="teacher")
    teacher.get("/api/photos?by=person&key=1")
    with world.pool.connection() as conn:
        assert conn.execute("select action, children from audit.access_log").fetchall() == [{"action": "학생 사진 조회", "children": [1]}]


def test_teacher_accounts_are_admin_only(world: World) -> None:
    teacher = world.client("park", role="teacher")
    body = {"login_id": "lee", "name": "이교사", "password": "virtual-password", "my_password": "virtual-password"}
    assert teacher.post("/api/teachers", json=body).status_code == 403
    admin = world.client()
    assert admin.post("/api/teachers", json=body).status_code == 201
    assert admin.post("/api/teachers", json=body).status_code == 409


def test_the_answer_comes_after_the_save(world: World) -> None:
    """화면은 저장했다는 답을 받자마자 목록을 다시 읽는다. 답을 먼저 보내면 방금 추가한 것이 목록에 없다."""
    desk = open_desk(world)
    code = desk.admin.post("/api/orders/phones", json={"name": "가상 휴대폰"}).json()["code"]

    def saved_first(client: TestClient, path: str, body: dict[str, str], query: str) -> bool:
        inside, seen = client.app, []

        async def watched(scope: Any, receive: Any, send: Any) -> None:
            async def answer(message: Any) -> None:
                if message["type"] == "http.response.start":
                    assert message["status"] < 300
                    with world.pool.connection() as conn:
                        seen.append(conn.execute(query).fetchone() is not None)
                await send(message)

            await inside(scope, receive, answer)  # type: ignore[arg-type, misc]

        TestClient(watched, cookies=dict(client.cookies)).post(path, json=body)
        return seen == [True]

    teacher = {"login_id": "lee", "name": "이가상", "password": "virtual-password", "my_password": "virtual-password"}
    assert saved_first(desk.admin, "/api/teachers", teacher, "select 1 from teachers where login_id = 'lee'")
    assert saved_first(desk.outside, "/api/bank/link", {"code": code}, "select 1 from intake.bank_links")


def test_uncertain_face_goes_to_review(world: World) -> None:
    admin = world.client()
    twin_a = enroll(admin, "가상하나", 3, hair=0)
    twin_b = enroll(admin, "가상두리", 3, hair=0)
    world.drive.put("261220", "a", picture(0))
    world.sync()
    [question] = admin.get("/api/review").json()
    assert question["student_id"] in (twin_a, twin_b)
    assert admin.get("/api/gallery?by=person").json() == []
    admin.post("/api/photos/1/people", json={"student_id": question["student_id"], "present": True})
    assert admin.get("/api/review").json() == []
    assert len(admin.get("/api/gallery?by=person").json()) == 1
    admin.post("/api/photos/1/people", json={"student_id": question["student_id"], "present": None})
    assert admin.get("/api/review").json() == [question]


def test_real_passwords_are_hashed_with_full_strength() -> None:
    """시험은 가벼운 해시를 쓰므로, 운영의 해시가 약해지지 않았는지 따로 확인한다."""
    made = hashlib.scrypt(b"virtual-password", salt=b"virtual-salt", n=2**15, r=8, p=1, maxmem=2**26)
    assert STRONG_SCRYPT("virtual-password", b"virtual-salt") == made
