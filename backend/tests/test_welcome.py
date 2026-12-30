"""새 친구 4주 과정: 주차마다 누가, 어느 아이디로, 어디에서 완료했는지 남는다. 이름과 번호는 모두 가상이다."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD, World
from test_team import add

PIN = "739164"
TABLET = "/api/tablet/newcomers"


def ok(response: Any) -> Any:
    assert response.is_success, response.text
    return response.json()


@pytest.fixture
def admin(world: World) -> TestClient:
    client = world.client()
    ok(client.put("/api/tablet-pin", json={"pin": PIN}))
    return client


def journey(client: TestClient, which: str = "newcomers") -> dict[str, Any]:
    [friend] = ok(client.get("/api/newcomers"))[which]
    return dict(friend)


def lowered(world: World, name: str) -> TestClient:
    device = world.client(name, "teacher")
    ok(device.post("/api/student-screen"))
    return device


def test_weeks_run_in_order_then_a_mate_is_connected(admin: TestClient) -> None:
    friend, senior = add(admin, "가상 새벽", newcomer=True), add(admin, "가상 육학년", 6)
    path = f"/api/newcomers/{friend}"
    assert admin.post(f"{path}/weeks/2").status_code == admin.post(f"{path}/weeks/2/complete").status_code == 409
    for week in range(1, 5):
        assert admin.post(f"{path}/mate", json={"mate_id": senior}).status_code == 409
        ok(admin.post(f"{path}/weeks/{week}"))
        assert admin.post(f"{path}/weeks/{week + 1}").status_code == 409  # 완료해야 다음 주차를 시작한다.
        assert journey(admin)["done"] == week - 1
        ok(admin.post(f"{path}/weeks/{week}/complete"))
    assert admin.post(f"{path}/weeks/5/complete").status_code == admin.post(f"{path}/weeks/4/complete").status_code == 409
    assert [mate["name"] for mate in ok(admin.get("/api/newcomers"))["mates"]] == ["가상 육학년"]
    ok(admin.post(f"{path}/mate", json={"mate_id": senior}))
    assert ok(admin.get("/api/newcomers"))["newcomers"] == []
    # 과정을 마친 뒤에도 기록은 남고, 고칠 수 없다.
    assert [record["completer"] for record in journey(admin, "finished")["records"]] == ["admin 선생님"] * 4
    assert admin.delete(f"{path}/weeks/4/complete").status_code == 409


def test_the_teacher_who_presses_complete_is_recorded_with_the_account(world: World, admin: TestClient) -> None:
    friend = add(admin, "가상 새벽", newcomer=True)
    path = f"/api/newcomers/{friend}/weeks"
    park, kim = world.client("park", "teacher"), world.client("kim", "teacher")
    ok(park.post(f"{path}/1"))
    [started] = journey(admin)["records"]
    assert (started["completed_at"], started["completer"], started["login_id"]) == (None, None, None)
    ok(kim.post(f"{path}/1/complete"))
    ok(park.post(f"{path}/2/complete"))  # 시작을 누르지 않고 수업한 주차
    first, second = journey(admin)["records"]
    assert first["completed_at"] and not first["on_tablet"]
    assert (first["completer"], first["account"], first["login_id"]) == ("kim 선생님", "kim 선생님", "kim")
    assert (second["week"], second["login_id"]) == (2, "park")


def test_only_the_last_completion_can_be_undone(admin: TestClient) -> None:
    friend = add(admin, "가상 새벽", newcomer=True)
    path = f"/api/newcomers/{friend}/weeks"
    ok(admin.post(f"{path}/1/complete")), ok(admin.post(f"{path}/2/complete"))
    assert admin.delete(f"{path}/1/complete").status_code == admin.delete(f"{path}/2").status_code == 409
    ok(admin.post(f"{path}/3"))
    assert admin.delete(f"{path}/2/complete").status_code == 409
    ok(admin.delete(f"{path}/3")), ok(admin.delete(f"{path}/2/complete"))
    found = journey(admin)
    assert found["done"] == 1 and [record["completer"] for record in found["records"]] == ["admin 선생님", None]


def test_a_shared_tablet_records_the_chosen_teacher_and_its_own_account(world: World, admin: TestClient) -> None:
    friend = add(admin, "가상 새벽", newcomer=True)
    add(admin, "가상 하늘")
    tablet, device, kim = world.client("tablet", "tablet"), lowered(world, "park"), world.client("kim", "teacher")
    kim_id = ok(kim.get("/api/me"))["id"]
    for client in (tablet, device):  # 확인하기 전에는 이름이 나오지 않고 완료할 수도 없다.
        assert client.get(TABLET).status_code == 403
        assert client.post(f"{TABLET}/{friend}/weeks/1", json={"teacher_id": kim_id}).status_code == 403
        ok(client.post("/api/tablet/teacher", json={"pin": PIN}))
    found = ok(tablet.get(TABLET))
    assert found["friends"] == [{"id": friend, "name": "가상 새벽", "done": 0}]
    assert [teacher["name"] for teacher in found["teachers"]] == ["admin 선생님", "kim 선생님", "park 선생님"]
    assert ok(tablet.post(f"{TABLET}/{friend}/weeks/1", json={"teacher_id": kim_id})) == {"completer": "kim 선생님"}
    ok(device.post(f"{TABLET}/{friend}/weeks/2", json={"name": "  가상 도우미 "}))
    first, second = journey(admin)["records"]
    assert (first["completer"], first["login_id"], first["on_tablet"]) == ("kim 선생님", "tablet", True)
    assert (second["completer"], second["login_id"], second["on_tablet"]) == ("가상 도우미", "park", True)
    # 닫으면 다시 잠긴다.
    ok(device.delete("/api/tablet/teacher"))
    assert device.get(TABLET).status_code == device.post(f"{TABLET}/{friend}/weeks/3", json={"name": "가상"}).status_code == 403


def test_the_tablet_needs_exactly_one_known_name(world: World, admin: TestClient) -> None:
    friend = add(admin, "가상 새벽", newcomer=True)
    tablet, kim = world.client("tablet", "tablet"), world.client("kim", "teacher")
    ok(tablet.post("/api/tablet/teacher", json={"login_id": "kim", "password": PASSWORD}))
    kim_id, tablet_id = ok(kim.get("/api/me"))["id"], ok(tablet.get("/api/me"))["id"]
    path = f"{TABLET}/{friend}/weeks/1"
    for body in ({}, {"name": "  "}, {"name": "가" * 21}, {"name": "가상", "teacher_id": kim_id}):
        assert tablet.post(path, json=body).status_code == 422
    for unknown in (tablet_id, 999_999):
        assert tablet.post(path, json={"teacher_id": unknown}).status_code == 404
    assert tablet.post(f"{TABLET}/{friend}/weeks/2", json={"teacher_id": kim_id}).status_code == 409
    ok(tablet.post(path, json={"teacher_id": kim_id}))
    assert tablet.post(path, json={"teacher_id": kim_id}).status_code == 409
    [record] = journey(admin)["records"]
    assert (record["login_id"], record["on_tablet"]) == ("kim", True)  # 개인 비밀번호로 열었으면 그 선생님의 아이디


def test_completions_and_undos_stay_in_the_access_log(world: World, admin: TestClient) -> None:
    friend = add(admin, "가상 새벽", newcomer=True)
    ok(admin.post(f"/api/newcomers/{friend}/weeks/1/complete")), ok(admin.delete(f"/api/newcomers/{friend}/weeks/1/complete"))
    with world.pool.connection() as conn:
        rows = conn.execute("select action, target, children from audit.access_log where action like '새 친구 과정%' order by id").fetchall()
    assert [(row["action"], row["target"], row["children"]) for row in rows] == [
        ("새 친구 과정 완료", "1", [friend]), ("새 친구 과정 완료 취소", "1", [friend]),
    ]
