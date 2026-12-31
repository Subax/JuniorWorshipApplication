"""열람 전용 데모 계정: 일반 선생님의 화면을 보기만 하고, 서버가 저장하는 요청을 모두 막는다."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import create_admin, todos
from app.auth import Teacher
from conftest import PASSWORD, World, enroll
from outside_help import account, come_in, device, open_to_the_world, shared_code, try_login
from test_addresses import guards
from test_role_screens import EVERYTHING

READ_ONLY = "열람 전용 계정에서는 저장하거나 바꿀 수 없습니다."


def make_demo(world: World) -> None:
    with world.pool.connection() as conn:
        create_admin.make_demo(conn, world.settings)


@pytest.fixture
def demo(world: World) -> TestClient:
    world.settings = replace(world.settings, photo_source="demo")
    world.client()  # 관리자
    make_demo(world)
    client = world.visitor()
    assert client.post("/api/login", json={"login_id": "demo", "password": "demo"}).status_code == 200
    return client


def test_it_sees_what_a_plain_teacher_sees(world: World, demo: TestClient) -> None:
    child = enroll(world.client(), "가상 하늘", 3, 0)
    me = demo.get("/api/me").json()
    assert (me["role"], me["roles"], me["view_only"], me["password_temporary"]) == ("teacher", [], True, False)
    assert demo.get("/api/me/screen").json()["next_step"] is None  # 저장이 필요한 첫 안내를 건너뛴다.
    assert demo.get("/api/today").status_code == demo.get("/api/students").status_code == 200
    assert child in [each["id"] for each in demo.get("/api/students").json()]
    assert demo.get("/api/teachers").status_code == demo.get("/api/settings").status_code == 403


def test_every_address_that_saves_is_refused(world: World, demo: TestClient) -> None:
    """새 주소를 만들어도 자동으로 막힌다. 확인 번호 보기도 막아, 데모 계정으로 다른 선생님의 두 번째 확인을 얻지 못한다."""
    assert world.client().put("/api/settings/modules", json={"on": EVERYTHING}).status_code == 200
    saves = [(method, path) for (method, path), names in guards(world).items() if method not in ("GET", "HEAD") and "_account" in names]
    assert len(saves) > 100 and ("POST", "/api/me/devices/code") in saves
    for method, path in saves:
        for name in ("student_id", "teacher_id"):
            path = path.replace(f"{{{name}}}", "1")
        answer = demo.request(method, path.replace("{", "").replace("}", ""))
        assert (answer.status_code, answer.json()["detail"]) == (403, READ_ONLY), (method, path)
    assert demo.get("/api/me").status_code == 200
    assert demo.post("/api/logout").status_code == 200


def test_it_cannot_open_the_check_on_a_tablet(world: World, demo: TestClient) -> None:
    lent = world.client("lee", "teacher")
    assert lent.post("/api/student-screen").status_code == 200
    answer = lent.post("/api/tablet/teacher", json={"login_id": "demo", "password": "demo"})
    assert answer.status_code == 403 and answer.json()["detail"] == READ_ONLY


def test_an_admin_demo_is_lowered_and_thrown_out(world: World) -> None:
    world.settings = replace(world.settings, photo_source="demo")
    world.client()
    old = world.client("demo", "admin")
    number = old.get("/api/me").json()["id"]
    with world.pool.connection() as conn:
        todos.add(conn, "login:1:1", "계정", "이가상 선생님이 새 기기에서 로그인했습니다", "#/teachers", number)
    make_demo(world)
    with world.pool.connection() as conn:
        assert todos.mine(conn, Teacher(number, "데모", "teacher", view_only=True), []) == []
    assert old.get("/api/me").status_code == 401
    assert world.visitor().post("/api/login", json={"login_id": "demo", "password": PASSWORD}).status_code == 401
    make_demo(world)  # 다시 실행해도 같다.
    listed = next(each for each in world.client().get("/api/teachers").json() if each["login_id"] == "demo")
    assert (listed["role"], listed["roles"], listed["view_only"], listed["active"]) == ("teacher", [], True, True)


def test_the_last_admin_is_not_lowered(world: World) -> None:
    world.settings = replace(world.settings, photo_source="demo")
    world.client("demo", "admin")
    with pytest.raises(SystemExit, match="마지막 관리자"):
        make_demo(world)


def test_it_is_only_for_servers_with_virtual_data(world: World, demo: TestClient) -> None:
    """짧은 비밀번호이므로, 실제 자료를 연결하면 만들 수도 볼 수도 없다."""
    world.settings = replace(world.settings, photo_source="google")
    with pytest.raises(SystemExit, match="가상 자료"):
        make_demo(world)
    client = world.visitor()
    client.post("/api/login", json={"login_id": "demo", "password": "demo"})
    assert client.get("/api/me").status_code == client.get("/api/students").status_code == 401


def test_an_admin_cannot_raise_it_and_a_new_password_is_not_temporary(world: World, demo: TestClient) -> None:
    admin, number = world.client(), demo.get("/api/me").json()["id"]
    raised = admin.put(f"/api/teachers/{number}/powers", json={"my_password": PASSWORD, "admin": True, "roles": []})
    assert raised.status_code == 409 and "열람 전용" in raised.json()["detail"]
    assert admin.post(f"/api/teachers/{number}/password", json={"password": "another-virtual-one", "my_password": PASSWORD}).status_code == 200
    again = world.visitor()
    assert again.post("/api/login", json={"login_id": "demo", "password": "another-virtual-one"}).status_code == 200
    assert again.get("/api/students").status_code == 200


def test_a_new_device_still_needs_the_shared_code(world: World) -> None:
    open_to_the_world(world)
    world.settings = replace(world.settings, photo_source="demo")
    account(world, "boss", "admin")
    make_demo(world)
    phone = device(world)
    assert try_login(phone, "demo", "demo") == (200, True)
    assert phone.post("/api/login/code", json={"code": shared_code(world)}).status_code == 200
    assert phone.get("/api/me").json()["view_only"]
    boss = come_in(world, "boss")
    assert [each["title"] for each in boss.get("/api/todos").json() if "데모" in each["title"]]
    assert not [each for each in phone.get("/api/todos").json() if "새 기기" in each["title"]]
