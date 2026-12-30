"""안전 카드와 사고 기록: 모든 선생님이 보고 남기며, 볼 때마다 열람 기록이 남고, 지우지 않고 정정한다."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.deps import now
from conftest import PASSWORD, World


def ok(response: Any) -> Any:
    assert response.is_success, response.text
    return response.json()


def add(admin: TestClient, name: str, class_id: int | None = None) -> int:
    child = ok(admin.post("/api/students", json={"name": name, "grade": 3, "consent_signed_on": "2026-12-01"}))["id"]
    if class_id:
        ok(admin.put(f"/api/students/{child}/class", json={"class_id": class_id}))
    return int(child)


def write(client: TestClient, child: int, field: str, value: Any) -> None:
    ok(client.put(f"/api/children/{child}/fields/{field}", json={"before": None, "after": value}))


FALL = {
    "happened_at": (now() - timedelta(hours=1)).isoformat(), "place": "2층 복도", "what": "뛰다가 넘어짐", "action": "소독과 밴드",
    "guardian_told": False,
}


@pytest.fixture
def admin(world: World) -> TestClient:
    client = world.client()
    ok(client.put("/api/settings/modules", json={"on": ["safety"]}))
    return client


@pytest.fixture
def teacher(world: World, admin: TestClient) -> TestClient:
    client = world.client("one", "teacher")
    room = ok(admin.post("/api/classes", json={"name": "1반"}))["id"]
    ok(admin.put(f"/api/classes/{room}", json={"name": "1반", "teacher_ids": [client.get("/api/me").json()["id"]]}))
    add(admin, "가상 하늘", room), add(admin, "가상 바다")
    return client


def test_a_card_gathers_what_the_document_knows(admin: TestClient, teacher: TestClient) -> None:
    listed = ok(teacher.get("/api/safety/cards"))
    assert [(card["name"], card["mine"], card["allergies"]) for card in listed] == [("가상 하늘", True, None), ("가상 바다", False, None)]
    # 목록에는 연락처를 넣지 않는다. 누구의 연락처를 봤는지는 카드를 연 기록으로 남는다.
    assert set(listed[0]) == {"id", "name", "grade", "class_name", "mine", "allergies"}
    card = ok(teacher.get(f"/api/safety/cards/{listed[0]['id']}"))
    assert card["missing"] == ["알레르기", "건강 주의", "귀가 방법", "비상 연락처", "데려갈 수 있는 사람", "보호자", "연락처"]
    child = card["id"]
    write(teacher, child, "safety/allergies", [])
    write(teacher, child, "safety/emergency_contacts", ["할머니 010-0000-1002"])
    write(teacher, child, "safety/pickup_people", ["어머니", " 할머니 ", ""])
    write(teacher, child, "basic/phone", "01000001001")
    card = ok(teacher.get(f"/api/safety/cards/{child}"))
    assert (card["allergies"], card["pickup_people"], card["phone"]) == ([], ["어머니", "할머니"], "010-0000-1001")
    assert card["missing"] == ["건강 주의", "귀가 방법", "보호자"]
    assert ok(teacher.get("/api/safety/cards"))[0]["allergies"] == []
    assert "likes" not in card and "records" not in card


def test_every_teacher_sees_every_card_and_the_tablet_none(world: World, admin: TestClient, teacher: TestClient) -> None:
    child = ok(teacher.get("/api/safety/cards"))[0]["id"]
    made = ok(teacher.post(f"/api/safety/cards/{child}/incidents", json=FALL))["id"]
    other = world.client("other", "teacher")
    me = other.get("/api/me").json()["id"]
    for roles, can_edit in (([], False), (["events"], False), (["broadcast"], False), (["homeroom"], False), (["pastor"], True)):
        ok(admin.put(f"/api/teachers/{me}", json={"name": "가상", "my_password": PASSWORD, "admin": False, "roles": roles}))
        assert len(ok(other.get("/api/safety/cards"))) == 2
        assert ok(other.get(f"/api/safety/cards/{child}"))["can_edit"] is can_edit
        [incident] = ok(other.get(f"/api/safety/cards/{child}/incidents"))
        assert (incident["id"], incident["can_correct"]) == (made, can_edit)
    ok(admin.put(f"/api/teachers/{me}", json={"name": "가상", "my_password": PASSWORD, "admin": False, "roles": []}))
    assert other.post(f"/api/safety/incidents/{made}/corrections", json=FALL | {"reason": "가"}).status_code == 403
    # 사고 기록은 누구나 남기고, 내가 남긴 기록은 내가 정정한다.
    mine = ok(other.post(f"/api/safety/cards/{child}/incidents", json=FALL))["id"]
    ok(other.post(f"/api/safety/incidents/{mine}/corrections", json=FALL | {"reason": "가"}))
    assert {row["teacher"]: row["can_correct"] for row in ok(other.get(f"/api/safety/cards/{child}/incidents"))} == {
        "가상": True, "one 선생님": False,
    }
    assert other.post("/api/safety/incidents/999/corrections", json=FALL | {"reason": "가"}).status_code == 404
    tablet = world.client("tablet", "tablet")
    for path in ("", f"/{child}", f"/{child}/incidents"):
        assert tablet.get(f"/api/safety/cards{path}").status_code == 403


def test_every_look_is_logged_without_names(world: World, teacher: TestClient) -> None:
    child, other = (card["id"] for card in ok(teacher.get("/api/safety/cards")))
    teacher.get(f"/api/safety/cards/{child}"), teacher.get(f"/api/safety/cards/{child}/incidents")
    with world.pool.connection() as conn:
        rows = conn.execute(
            "select action, target, children from audit.access_log where action like '안전%%' or action like '사고%%' order by id"
        ).fetchall()
    assert [(row["action"], row["target"], row["children"]) for row in rows] == [
        ("안전 카드 목록 조회", "", sorted([child, other])), ("안전 카드 조회", "", [child]), ("사고 기록 조회", "", [child]),
    ]


def test_incidents_are_corrected_and_never_replaced(world: World, teacher: TestClient) -> None:
    child = ok(teacher.get("/api/safety/cards"))[0]["id"]
    path = f"/api/safety/cards/{child}/incidents"
    first = ok(teacher.post(path, json=FALL))["id"]
    fixed = FALL | {"place": "1층 복도", "guardian_told": True}
    assert teacher.post(f"/api/safety/incidents/{first}/corrections", json=fixed).status_code == 422
    second = ok(teacher.post(f"/api/safety/incidents/{first}/corrections", json=fixed | {"reason": "장소를 잘못 적음"}))["id"]
    clash = teacher.post(f"/api/safety/incidents/{first}/corrections", json=fixed | {"reason": "다시"})
    assert clash.status_code == 409 and "최신 기록" in clash.json()["detail"]
    ok(teacher.post(f"/api/safety/incidents/{second}/corrections", json=fixed | {"action": "병원 방문", "reason": "조치 추가"}))
    [now_] = ok(teacher.get(path))
    assert (now_["place"], now_["action"], now_["guardian_told"], now_["teacher"]) == ("1층 복도", "병원 방문", True, "one 선생님")
    assert [(each["place"], each["guardian_told"]) for each in now_["earlier"]] == [("1층 복도", True), ("2층 복도", False)]
    for method in ("PUT", "PATCH", "DELETE"):
        assert teacher.request(method, f"/api/safety/incidents/{first}").status_code in (404, 405)


def test_bad_incidents(teacher: TestClient) -> None:
    child = ok(teacher.get("/api/safety/cards"))[0]["id"]
    path = f"/api/safety/cards/{child}/incidents"
    assert teacher.post(path, json=FALL | {"what": " "}).status_code == 422
    assert teacher.post(path, json=FALL | {"happened_at": "2026-12-20T11:00:00"}).status_code == 422
    assert teacher.post(path, json=FALL | {"happened_at": (now() + timedelta(hours=1)).isoformat()}).status_code == 409


def test_merge_and_erase_follow_the_child(world: World, admin: TestClient) -> None:
    keep, gone = add(admin, "가상 하늘"), add(admin, "가상 하늘")
    first = ok(admin.post(f"/api/safety/cards/{gone}/incidents", json=FALL))["id"]
    ok(admin.post(f"/api/safety/incidents/{first}/corrections", json=FALL | {"reason": "가"}))
    ok(admin.post("/api/students/merge", json={"keep_id": keep, "remove_id": gone}))
    assert len(ok(admin.get(f"/api/safety/cards/{keep}/incidents"))[0]["earlier"]) == 1
    ok(admin.post(f"/api/students/{keep}/erase", json={"name": "가상 하늘", "password": "virtual-password"}))
    with world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from personal.incidents").fetchone() == {"n": 0}


def test_the_module_starts_off(world: World) -> None:
    assert world.client().get("/api/safety/cards").status_code == 403
