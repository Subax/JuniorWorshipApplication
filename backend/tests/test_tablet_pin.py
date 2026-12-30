"""태블릿 공용 비밀번호: 선생님이 연 기기에서만 쓰고, 짐작으로는 열 수 없다. 숫자는 모두 가상이다."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import tablet_pin
from app.config import settings_from_env
from conftest import PASSWORD, World
from event_help import open_camp

PIN, WRONG = "739164", "111119"
LEAVE = "/api/student-screen/leave"


def ok(response: Any) -> Any:
    assert response.is_success, response.text
    return response.json()


@pytest.fixture
def admin(world: World) -> TestClient:
    client = world.client()
    ok(client.put("/api/tablet-pin", json={"pin": PIN}))
    return client


def opened(world: World, name: str = "park") -> TestClient:
    """선생님이 아이들 화면을 연 기기. 부를 때마다 다른 기기이다."""
    device = world.client(name, "teacher")
    ok(device.post("/api/student-screen"))
    return device


def leave(device: TestClient, **body: str) -> Any:
    return device.post(LEAVE, json=body)


def test_the_shared_pin_returns_to_the_teacher_who_opened_the_screen(world: World, admin: TestClient) -> None:
    device = opened(world)
    assert ok(device.get("/api/tablet/pin")) == {"set": True, "locked": False}
    before = device.cookies["jw_session"]
    assert leave(device, pin=WRONG).status_code == 401 and ok(device.get("/api/me"))["role"] == "tablet"
    ok(leave(device, pin=PIN))
    me = ok(device.get("/api/me"))
    assert (me["name"], me["role"]) == ("park 선생님", "teacher") and device.cookies["jw_session"] != before
    # 태블릿이 쓰던 로그인은 끝난다.
    assert world.visitor().get("/api/me", headers={"Cookie": f"jw_session={before}"}).status_code == 401


def test_without_a_shared_pin_the_personal_password_works_as_before(world: World) -> None:
    device = opened(world)
    assert ok(device.get("/api/tablet/pin")) == {"set": False, "locked": False}
    refused = leave(device, pin=PIN)
    assert refused.status_code == 401 and "정하지 않았습니다" in refused.json()["detail"]
    assert leave(device).status_code == 422 and leave(device, pin=PIN, password=PASSWORD).status_code == 422
    ok(leave(device, password=PASSWORD))
    assert ok(device.get("/api/me"))["role"] == "teacher"


def test_the_pin_works_only_on_a_device_a_teacher_opened(world: World, admin: TestClient) -> None:
    visitor = world.visitor()
    assert leave(visitor, pin=PIN).status_code == visitor.get("/api/tablet/pin").status_code == 401
    assert visitor.post("/api/login", json={"login_id": "admin", "password": PIN}).status_code == 401
    # 업무 화면인 기기와, 처음부터 학생용으로 등록한 태블릿에는 돌아갈 화면이 없다.
    for device in (world.client("park", "teacher"), world.client("tablet", "tablet")):
        refused = leave(device, pin=PIN)
        assert refused.status_code == 401 and "돌아갈 선생님 화면이 없습니다" in refused.json()["detail"]
    device = opened(world)
    with world.pool.connection() as conn:
        conn.execute("update teachers set active = false where login_id = 'park'")
    assert leave(device, pin=PIN).status_code == 401


def test_five_wrong_pins_lock_only_that_device_and_tell_the_admin(world: World, admin: TestClient) -> None:
    device, other = opened(world), opened(world, "kim")
    for left in range(5):
        assert leave(device, pin=WRONG).status_code == 401
        assert len(admin.get("/api/todos").json()) == (left == 4)
    refused = leave(device, pin=PIN)
    assert refused.status_code == 401 and "10분" in refused.json()["detail"]
    assert ok(device.get("/api/tablet/pin")) == {"set": True, "locked": True}
    [todo] = admin.get("/api/todos").json()
    assert "park 선생님" in todo["title"] and todo["href"] == "#/teachers/tablets" and PIN not in str(todo) and WRONG not in str(todo)
    assert "공용" not in str(opened(world, "lee").get("/api/todos").text)
    ok(leave(other, pin=PIN))
    # 잠긴 동안에도 본인의 비밀번호로는 돌아온다.
    ok(leave(device, password=PASSWORD))
    assert ok(device.get("/api/me"))["name"] == "park 선생님"


def test_the_lock_ends_after_ten_minutes_or_when_the_pin_changes(world: World, admin: TestClient) -> None:
    device = opened(world)
    for _ in range(5):
        leave(device, pin=WRONG)
    ok(admin.put("/api/tablet-pin", json={"pin": "802573"}))
    assert ok(device.get("/api/tablet/pin"))["locked"] is False
    for _ in range(5):
        leave(device, pin=PIN)
    assert leave(device, pin="802573").status_code == 401
    with world.pool.connection() as conn:
        conn.execute("update tablet_pin_failures set failed_at = failed_at - interval '10 minutes'")
    ok(leave(device, pin="802573"))


def test_many_devices_together_cannot_guess(world: World, admin: TestClient) -> None:
    devices = [opened(world, f"t{number}") for number in range(6)]
    tries = [leave(device, pin=WRONG).status_code for device in devices for _ in range(4)]
    assert set(tries) == {401}
    with world.pool.connection() as conn:
        row = conn.execute("select count(*)::int as n from tablet_pin_failures").fetchone()
    assert row == {"n": tablet_pin.ALL_FAILURES}
    fresh = opened(world, "fresh")
    refused = leave(fresh, pin=PIN)
    assert refused.status_code == 401 and "여러 태블릿" in refused.json()["detail"]
    assert ok(fresh.get("/api/tablet/pin"))["locked"] is True
    ok(leave(fresh, password=PASSWORD))


def test_guesses_at_the_same_moment_are_counted_one_by_one(world: World, admin: TestClient) -> None:
    device = opened(world)
    clients = [TestClient(device.app, cookies=device.cookies) for _ in range(8)]
    with ThreadPoolExecutor(8) as threads:
        assert set(threads.map(lambda client: leave(client, pin=WRONG).status_code, clients)) == {401}
    with world.pool.connection() as conn:
        assert conn.execute("select count(*)::int as n from tablet_pin_failures").fetchone() == {"n": 5}


def test_only_admins_choose_it_and_nobody_reads_it(world: World, admin: TestClient) -> None:
    teacher = world.client("park", "teacher")
    for method, body in (("GET", None), ("PUT", {"pin": "123456"}), ("DELETE", None)):
        assert teacher.request(method, "/api/tablet-pin", json=body).status_code == 403
    for bad in ("123", "123456789", "12a4", "１２３４", ""):
        assert admin.put("/api/tablet-pin", json={"pin": bad}).status_code == 422
    shown = ok(admin.get("/api/tablet-pin"))
    assert set(shown) == {"set", "set_at"} and shown["set"]
    with world.pool.connection() as conn:
        stored = str(conn.execute("select * from tablet_pin").fetchall())
        logs = str(conn.execute("select action, target from audit.access_log").fetchall())
    assert PIN not in stored + logs + admin.get("/api/settings").text + admin.get("/api/settings/changes").text + admin.get("/api/settings/export").text
    assert "태블릿 공용 비밀번호 변경" in logs
    ok(admin.delete("/api/tablet-pin"))
    assert ok(admin.get("/api/tablet-pin"))["set"] is False and leave(opened(world), pin=PIN).status_code == 401


def test_the_first_pin_comes_from_the_settings_file_once(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in (("DATABASE_URL", "x"), ("FACE_KEY", "x"), ("TABLET_PIN", PIN)):
        monkeypatch.setenv(name, value)
    assert settings_from_env().tablet_pin == PIN
    admin = world.client()
    with world.pool.connection() as conn:
        tablet_pin.start_with(conn, "")
        tablet_pin.start_with(conn, "12ab")  # 형식이 다르면 넣지 않고 앱은 시작한다.
        assert not tablet_pin.shown(conn)["set"]
        tablet_pin.start_with(conn, PIN)
    ok(leave(opened(world), pin=PIN))
    # 관리자가 바꾸거나 사용을 중지한 뒤에는 파일의 값으로 돌아가지 않는다.
    ok(admin.put("/api/tablet-pin", json={"pin": "802573"}))
    with world.pool.connection() as conn:
        tablet_pin.start_with(conn, PIN)
    assert leave(opened(world), pin=PIN).status_code == 401
    ok(admin.delete("/api/tablet-pin"))
    with world.pool.connection() as conn:
        tablet_pin.start_with(conn, PIN)
        assert not tablet_pin.shown(conn)["set"]


def test_the_pin_opens_the_headcount_on_every_tablet(world: World) -> None:
    camp = open_camp(world)
    rider = camp.apply(allergies=[], medicine="", health_agreed=True)
    bus = camp.admin.post(f"{camp.path}/buses", json={"name": "가는 버스"}).json()[0]["id"]
    camp.shift(-30)
    ok(camp.admin.put("/api/tablet-pin", json={"pin": PIN}))
    unlock, people = "/api/tablet/events/unlock", f"/api/tablet/events/{camp.event}/bus/{bus}"
    fixed, borrowed = world.client("tablet", "tablet"), opened(world)
    for device, name in ((fixed, "tablet 선생님"), (borrowed, "park 선생님")):
        assert device.get(people).status_code == 403
        assert device.post(unlock, json={"pin": WRONG}).status_code == 403
        ok(device.post(unlock, json={"pin": PIN}))
        assert [child["name"] for child in ok(device.get(people))] == ["가상 노을"]
        ok(device.put(f"{people}/{rider['number']}", json={"here": True}))
        with world.pool.connection() as conn:
            # 아이디를 묻지 않으므로 등록한 태블릿은 태블릿의 이름으로, 선생님이 연 기기는 그 선생님으로 남는다.
            query = "select t.name from {} join teachers t on t.id = {} order by {} desc limit 1"
            for table, who, order in (("event_marks m", "m.marked_by", "m.number"), ("audit.access_log l", "l.teacher_id", "l.id")):
                assert conn.execute(query.format(table, who, order)).fetchone() == {"name": name}  # type: ignore[arg-type]
        ok(device.put(f"{people}/{rider['number']}", json={"here": False}))
        assert ok(device.get("/api/me"))["role"] == "tablet"
    # 업무 화면에서는 이 비밀번호로 여는 것이 없다.
    assert world.client("lee", "teacher").post(unlock, json={"pin": PIN}).status_code == 403
