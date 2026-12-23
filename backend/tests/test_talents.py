from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from conftest import World


def add(client: TestClient, name: str, grade: int) -> int:
    body = {"name": name, "grade": grade, "consent_signed_on": "2026-12-01"}
    return int(client.post("/api/students", json=body).json()["id"])


def give(client: TestClient, target: dict, amount: int = 5) -> dict:
    response = client.post("/api/talents/grants", json={"target": target, "amount": amount, "reason": "암송"})
    assert response.status_code == 201, response.text
    return response.json()


def balances(client: TestClient) -> dict[str, tuple[int, int]]:
    return {w["name"]: (w["balance"], w["waiting"]) for w in client.get("/api/talents").json()["wallets"]}


@pytest.fixture
def admin(world: World) -> TestClient:
    return world.client()


def test_grants_reach_everyone_a_grade_or_one_student(admin: TestClient) -> None:
    sky, _, _ = add(admin, "하늘", 3), add(admin, "바다", 3), add(admin, "노을", 6)
    assert give(admin, {"kind": "everyone"}, 1)["students"] == 3
    assert give(admin, {"kind": "grade", "grade": 3}, 10)["students"] == 2
    give(admin, {"kind": "student", "student_id": sky}, 100)
    assert balances(admin) == {"하늘": (0, 111), "바다": (0, 11), "노을": (0, 1)}


def test_student_claims_once(admin: TestClient) -> None:
    sky = add(admin, "하늘", 3)
    give(admin, {"kind": "everyone"})
    assert admin.get(f"/api/tablet/talents/{sky}").json()["gifts"][0]["reason"] == "암송"
    for _ in range(2):
        assert admin.post(f"/api/tablet/talents/{sky}/claim").json() == {"balance": 5, "gifts": []}


def test_market_never_overspends(admin: TestClient) -> None:
    sky = add(admin, "하늘", 3)
    give(admin, {"kind": "everyone"})
    unclaimed = admin.post("/api/talents/spend", json={"student_id": sky, "amount": 1})
    assert unclaimed.status_code == 409
    admin.post(f"/api/tablet/talents/{sky}/claim")
    with ThreadPoolExecutor(4) as threads:
        codes = list(
            threads.map(
                lambda _: admin.post("/api/talents/spend", json={"student_id": sky, "amount": 3}).status_code, range(4)
            )
        )
    assert sorted(codes) == [201, 409, 409, 409]
    assert balances(admin)["하늘"] == (2, 0)


def test_cancelling_a_purchase_returns_talents(admin: TestClient) -> None:
    sky = add(admin, "하늘", 3)
    give(admin, {"kind": "everyone"})
    admin.post(f"/api/tablet/talents/{sky}/claim")
    batch = admin.post("/api/talents/spend", json={"student_id": sky, "amount": 3}).json()["batch_id"]
    for _ in range(2):
        assert admin.post(f"/api/talents/batches/{batch}/cancel").status_code == 200
    assert balances(admin)["하늘"] == (5, 0)


def test_spent_grant_cannot_be_cancelled(admin: TestClient) -> None:
    sky = add(admin, "하늘", 3)
    batch = give(admin, {"kind": "everyone"})["batch_id"]
    admin.post(f"/api/tablet/talents/{sky}/claim")
    admin.post("/api/talents/spend", json={"student_id": sky, "amount": 3})
    assert admin.post(f"/api/talents/batches/{batch}/cancel").status_code == 409
    assert balances(admin)["하늘"] == (2, 0)


def test_grant_without_students_is_refused(admin: TestClient) -> None:
    body = {"target": {"kind": "grade", "grade": 2}, "amount": 1, "reason": "암송"}
    assert admin.post("/api/talents/grants", json=body).status_code == 409
