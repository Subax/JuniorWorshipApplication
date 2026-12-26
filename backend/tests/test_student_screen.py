"""교사가 메인 화면에서 학생용 화면으로 바꾼 기기는 다시 로그인하기 전까지 교사 기능을 쓸 수 없다."""

from conftest import PASSWORD, World

TEACHER_PAGES = ("/api/students", "/api/talents", "/api/gallery?by=date", "/api/attendance?held_on=2026-12-20", "/api/teachers")


def test_student_screen_locks_the_teacher_out_until_the_next_login(world: World) -> None:
    device = world.client()
    assert device.get("/api/me").json()["role"] == "admin"
    assert device.post("/api/student-screen").status_code == 200
    assert device.get("/api/me").json()["role"] == "tablet"
    for page in TEACHER_PAGES:
        assert device.get(page).status_code == 403
    assert device.get("/api/tablet/students?grade=3").status_code == 200
    assert device.get("/api/textbook").status_code == 200

    assert device.post("/api/login", json={"login_id": "admin", "password": "wrong"}).status_code == 401
    assert device.get("/api/me").json()["role"] == "tablet"
    assert device.post("/api/login", json={"login_id": "admin", "password": PASSWORD}).status_code == 200
    assert device.get("/api/me").json()["role"] == "admin"


def test_student_screen_needs_the_students_ticket(world: World) -> None:
    device = world.client()
    student = device.post("/api/students", json={"name": "하늘", "grade": 3, "consent_signed_on": "2026-12-01"}).json()["id"]
    arrive = {"url": "/api/tablet/arrive", "json": {"student_id": student}}
    device.post("/api/student-screen")
    assert device.post(**arrive).status_code == 403
    ticket = device.post("/api/tablet/enter", json={"student_id": student}).json()["ticket"]
    assert device.post(**arrive, headers={"X-Ticket": ticket}).status_code == 200


def test_only_this_device_changes(world: World) -> None:
    tablet, phone = world.client(), world.client()
    tablet.post("/api/student-screen")
    assert phone.get("/api/students").status_code == 200


def test_a_visitor_cannot_open_the_student_screen(world: World) -> None:
    assert world.visitor().post("/api/student-screen").status_code == 401

