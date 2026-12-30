"""태블릿 전용 웹앱: 등록 번호로 한 번 연결하고, 분실하면 관리자가 연결을 해제한다."""

from datetime import timedelta

from fastapi.testclient import TestClient

from conftest import PASSWORD, World
from test_student_screen import TEACHER_PAGES


def new_device(admin: TestClient, name: str = "1층 입구") -> dict[str, object]:
    made = admin.post("/api/devices", json={"name": name})
    assert made.status_code == 201, made.text
    return dict(made.json())


def test_a_registered_tablet_opens_only_the_student_screen(world: World) -> None:
    admin, tablet = world.client(), world.visitor()
    code = new_device(admin)["code"]
    assert isinstance(code, str) and len(code) == 8 and code.isdigit()
    assert tablet.post("/api/devices/register", json={"code": code}).status_code == 200
    me = tablet.get("/api/me").json()
    assert (me["name"], me["role"], me["dedicated"]) == ("1층 입구", "tablet", True)
    assert tablet.get("/api/tablet/students?grade=3").status_code == 200
    for page in (*TEACHER_PAGES, "/api/devices"):
        assert tablet.get(page).status_code == 403


def test_a_code_works_once_and_expires(world: World) -> None:
    admin = world.client()
    device = new_device(admin)
    assert world.visitor().post("/api/devices/register", json={"code": device["code"]}).status_code == 200
    assert world.visitor().post("/api/devices/register", json={"code": device["code"]}).status_code == 401
    late = new_device(admin, "2층")
    with world.pool.connection() as conn:
        conn.execute("update device_codes set expires_at = now() - interval '1 second'")
    assert world.visitor().post("/api/devices/register", json={"code": late["code"]}).status_code == 401
    # 시간이 지나면 같은 기기의 번호를 다시 만든다.
    again = admin.post(f"/api/devices/{late['id']}/code").json()["code"]
    assert world.visitor().post("/api/devices/register", json={"code": again}).status_code == 200


def test_guessing_codes_is_blocked(world: World) -> None:
    code = new_device(world.client())["code"]
    stranger = world.visitor()
    for guess in range(5):
        assert stranger.post("/api/devices/register", json={"code": f"{guess:08}"}).status_code == 401
    assert world.visitor().post("/api/devices/register", json={"code": code}).status_code == 401


def test_a_lost_tablet_is_disconnected_at_once(world: World) -> None:
    admin, tablet = world.client(), world.visitor()
    device = new_device(admin)
    assert admin.get("/api/devices").json()[0]["connected"] is False
    tablet.post("/api/devices/register", json={"code": device["code"]})
    [listed] = admin.get("/api/devices").json()
    assert (listed["name"], listed["connected"]) == ("1층 입구", True)
    assert admin.delete(f"/api/devices/{device['id']}").status_code == 200
    assert tablet.get("/api/me").status_code == 401
    assert admin.get("/api/devices").json() == []


def test_only_admins_manage_devices_and_teachers_are_not_devices(world: World) -> None:
    admin, teacher = world.client(), world.client("teacher", "teacher")
    assert teacher.post("/api/devices", json={"name": "몰래"}).status_code == 403
    me = teacher.get("/api/me").json()["id"]
    assert admin.delete(f"/api/devices/{me}").status_code == 404
    assert teacher.get("/api/me").status_code == 200


def test_using_the_tablet_keeps_it_connected(world: World) -> None:
    admin, tablet = world.client(), world.visitor()
    tablet.post("/api/devices/register", json={"code": new_device(admin)["code"]})
    with world.pool.connection() as conn:
        conn.execute("update sessions s set expires_at = now() + interval '1 day' from teachers t where t.id = s.teacher_id and t.role = 'tablet'")
    assert "jw_session" in tablet.get("/api/me").headers["set-cookie"]
    with world.pool.connection() as conn:
        row = conn.execute("select max(expires_at) - now() as left from sessions").fetchone()
    assert row is not None and row["left"] > timedelta(days=300)


def test_the_teacher_returns_with_only_the_password(world: World) -> None:
    device = world.client()
    device.post("/api/student-screen")
    assert device.get("/api/me").json()["dedicated"] is False
    assert device.post("/api/student-screen/leave", json={"password": "wrong"}).status_code == 401
    assert device.get("/api/me").json()["role"] == "tablet"
    assert device.post("/api/student-screen/leave", json={"password": PASSWORD}).status_code == 200
    assert device.get("/api/me").json()["role"] == "admin"


def test_children_cannot_guess_the_password_forever(world: World) -> None:
    device = world.client()
    device.post("/api/student-screen")
    for _ in range(5):
        device.post("/api/student-screen/leave", json={"password": "wrong"})
    locked = device.post("/api/student-screen/leave", json={"password": PASSWORD})
    assert locked.status_code == 401
    assert "잠겼습니다" in locked.json()["detail"]


def test_a_registered_tablet_has_no_way_into_the_teacher_screen(world: World) -> None:
    admin, tablet = world.client(), world.visitor()
    tablet.post("/api/devices/register", json={"code": new_device(admin)["code"]})
    assert tablet.post("/api/student-screen/leave", json={"password": PASSWORD}).status_code == 401
    assert tablet.get("/api/me").json()["role"] == "tablet"


def test_the_list_shows_when_a_tablet_was_last_used(world: World) -> None:
    admin, tablet = world.client(), world.visitor()
    tablet.post("/api/devices/register", json={"code": new_device(admin)["code"]})
    assert admin.get("/api/devices").json()[0]["seen_at"] is None
    tablet.get("/api/tablet/students?grade=3")
    assert admin.get("/api/devices").json()[0]["seen_at"] is not None
