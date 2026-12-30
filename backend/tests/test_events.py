from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from app.deps import now, today
from app.sources import SourceError
from conftest import World
from event_help import open_camp
from test_alerts import Outbox


def test_event_gets_a_folder_and_first_tasks(world: World) -> None:
    admin = world.client()
    body = {"name": "겨울캠프", "held_on": "2027-01-22"}
    assert admin.post("/api/events", json=body).status_code == 201
    assert admin.post("/api/events", json=body).status_code == 409
    assert world.events.folders == ["270122_겨울캠프"]
    [event] = admin.get("/api/events").json()["events"]
    assert [(t["title"], t["due_on"]) for t in event["tasks"]] == [
        ("기획서 작성", "2027-01-01"), ("준비물 준비", "2027-01-15"), ("결산 정리", "2027-01-29"),
    ]


def test_task_owner_and_completion(world: World) -> None:
    admin = world.client()
    admin.post("/api/events", json={"name": "겨울캠프", "held_on": "2027-01-22"})
    task = admin.get("/api/events").json()["events"][0]["tasks"][0]
    change = {"title": task["title"], "owner_id": 1, "due_on": "2027-01-05", "done": True}
    admin.put(f"/api/event-tasks/{task['id']}", json=change)
    [updated] = [t for t in admin.get("/api/events").json()["events"][0]["tasks"] if t["id"] == task["id"]]
    assert (updated["owner"], updated["due_on"], updated["done"]) == ("admin 선생님", "2027-01-05", True)


def test_file_named_after_a_student_is_flagged(world: World) -> None:
    admin = world.client()
    admin.post("/api/students", json={"name": "가상하늘", "grade": 3, "consent_signed_on": "2026-12-01"})
    event = admin.post("/api/events", json={"name": "캠프", "held_on": "2027-01-22"}).json()["id"]
    world.events.put_file("270122_캠프", "기획서")
    world.events.put_file("270122_캠프", "가상하늘 동의서")
    files = {f["name"]: f["has_student_name"] for f in admin.get(f"/api/events/{event}/files").json()}
    assert files == {"기획서": False, "가상하늘 동의서": True}


def test_motto_changes_by_year(world: World) -> None:
    admin = world.client()
    year = 2030
    assert world.client("park", role="teacher").put(f"/api/mottos/{year}", json={"text": "x"}).status_code == 403
    admin.put(f"/api/mottos/{year}", json={"text": "LOVE"})
    admin.put(f"/api/mottos/{year}", json={"text": "HOPE"})
    assert admin.get("/api/mottos").json()[0] == {"year": 2030, "text": "HOPE"}


def test_another_church_only_swaps_the_settings_file(world: World) -> None:
    church = replace(world.settings.church, name="가상교회", theme=replace(world.settings.church.theme, main="#3366CC"))
    world.settings = replace(world.settings, church=church)
    shown = world.visitor().get("/api/church").json()
    assert (shown["name"], shown["theme"]["main"]) == ("가상교회", "#3366CC")


# 드라이브 없이 등록


def test_an_event_can_be_added_before_the_drive_is_linked(world: World) -> None:
    drive, world.events = world.events, None  # type: ignore[assignment]
    admin = world.client()
    body = {"name": "가상 캠프", "held_on": "2027-01-22"}
    event = admin.post("/api/events", json=body).json()["id"]
    assert admin.post("/api/events", json=body).status_code == 409
    assert admin.post("/api/events", json={**body, "name": "가상/캠프"}).status_code == 422
    listed = admin.get("/api/events").json()
    assert not listed["connected"] and (listed["events"][0]["folder_id"], len(listed["events"][0]["tasks"])) == (None, 3)
    assert admin.get(f"/api/events/{event}/files").json() == []
    assert admin.post(f"/api/events/{event}/folder").status_code == 503

    world.events = drive
    admin = world.client()
    assert admin.post(f"/api/events/{event}/folder").status_code == 200
    assert admin.post(f"/api/events/{event}/folder").status_code == 200  # 두 번 눌러도 하나만 생긴다.
    assert drive.folders == ["270122_가상 캠프"]
    [shown] = admin.get("/api/events").json()["events"]
    assert shown["folder_id"] == "270122_가상 캠프" and shown["folder_link"]
    drive.put_file("270122_가상 캠프", "기획서")
    assert [file["name"] for file in admin.get(f"/api/events/{event}/files").json()] == ["기획서"]


def test_a_broken_drive_does_not_stop_adding_an_event(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise SourceError("구글 드라이브 연결 실패")

    monkeypatch.setattr(world.events, "children", fail)
    admin = world.client()
    assert admin.post("/api/events", json={"name": "가상 캠프", "held_on": "2027-01-22"}).status_code == 201
    assert admin.get("/api/events").json()["events"][0]["folder_id"] is None


# 이름과 날짜의 변경


def test_moving_an_event_moves_its_plan_and_asks_for_a_new_approval(world: World) -> None:
    lock = now().replace(microsecond=0) + timedelta(days=25)
    camp, outbox = open_camp(world, meals_lock_at=lock.isoformat()), Outbox()
    headers, made = camp.phone(), camp.apply()
    camp.approve()
    camp.round()
    camp.pay(headers, made["deposit_name"], 50_000)
    camp.send_all(outbox)
    camp.send_all(outbox, camp.at(23))  # 일주일 전 안내
    assert [template for _, template, _ in outbox.sent] == ["event_paid", "event_soon"]
    before = camp.admin.get(f"{camp.path}/signup").json()
    [task, *_] = camp.admin.get("/api/events").json()["events"][0]["tasks"]
    camp.admin.put(f"/api/event-tasks/{task['id']}", json={"title": task["title"], "owner_id": None, "due_on": task["due_on"], "done": True})

    start = today() + timedelta(days=37)
    assert camp.admin.put(camp.path, json={"name": "가상 새 캠프", "held_on": str(start)}).status_code == 200
    after = camp.admin.get(f"{camp.path}/signup").json()
    assert (after["name"], after["starts_on"], after["ends_on"]) == ("가상 새 캠프", str(start), str(start + timedelta(days=2)))
    assert [meal["id"] for meal in after["meals"]] == [meal["id"] for meal in before["meals"]]  # 고른 끼니는 그대로 이어진다.
    assert [meal["day"] for meal in after["meals"]] == [str(start + timedelta(days=n)) for n in (0, 0, 1, 1, 2)]
    assert datetime.fromisoformat(after["meals_lock_at"]) == lock + timedelta(days=7)
    assert after["closes_on"] == before["closes_on"] and not after["notices_approved"]
    [event] = camp.admin.get("/api/events").json()["events"]
    assert [(each["due_on"] == str(start - timedelta(days=days)), each["done"]) for each, days in zip(event["tasks"], (30, 7, -7), strict=False)] == [
        (False, True), (True, False), (True, False),
    ]
    assert camp.outside.get(f"/api/order-form/{camp.token}").json()["name"] == "가상 새 캠프"
    # 다시 승인하면 새 날짜에 맞춰 안내한다. 참가 확정은 두 번 보내지 않는다.
    camp.approve()
    outbox.sent.clear()
    camp.send_all(outbox, camp.at(23))
    assert outbox.sent == []
    camp.send_all(outbox, camp.at(30))
    assert [template for _, template, _ in outbox.sent] == ["event_soon"]


def test_an_earlier_date_pulls_the_closing_day_and_the_meal_count(world: World) -> None:
    camp = open_camp(world, meals_lock_at=(now() + timedelta(days=25)).isoformat())
    camp.apply()
    start = today() + timedelta(days=4)
    assert camp.admin.put(camp.path, json={"name": "가상 겨울캠프", "held_on": str(start)}).status_code == 200
    after = camp.admin.get(f"{camp.path}/signup").json()
    assert after["closes_on"] == str(start)  # 마감일은 행사 시작일보다 늦을 수 없다.
    assert all(meal["locked"] for meal in camp.admin.get(f"{camp.path}/meals").json()["meals"])  # 식수 마감이 지났다.
    camp.admin.put(camp.path, json={"name": "가상 겨울캠프", "held_on": str(today() + timedelta(days=40))})
    assert not any(meal["locked"] for meal in camp.admin.get(f"{camp.path}/meals").json()["meals"])


def test_what_cannot_be_moved(world: World) -> None:
    camp, helper = open_camp(world), world.client("helper", "teacher")
    body = {"name": "가상 겨울캠프", "held_on": str(today() + timedelta(days=40))}
    assert helper.put(camp.path, json=body).status_code == 403
    assert camp.admin.put(camp.path, json={**body, "held_on": str(today() - timedelta(days=1))}).status_code == 409
    assert camp.admin.put(camp.path, json={**body, "name": ""}).status_code == 422
    camp.shift(-31)
    assert camp.admin.put(camp.path, json=body).status_code == 409  # 이미 시작한 행사
    assert camp.admin.put(camp.path, json={"name": "가상 이름만", "held_on": str(today() - timedelta(days=1))}).status_code == 200


# 삭제


def test_only_an_admin_deletes_an_event_without_applications(world: World) -> None:
    camp, staff = open_camp(world), world.client("staff", "teacher")
    camp.admin.put(f"/api/teachers/{staff.get('/api/me').json()['id']}", json={"name": "staff", "admin": False, "roles": ["events"]})
    assert staff.delete(camp.path).status_code == 403
    made = camp.apply()  # 아직 접수함에 있는 신청도 센다.
    refused = camp.admin.delete(camp.path)
    assert refused.status_code == 409 and "신청" in refused.json()["detail"]
    camp.round()
    camp.outside.delete(f"/api/my-order/{made['receipt']}")
    assert camp.admin.delete(camp.path).status_code == 409  # 취소한 신청의 기록도 남아 있다.

    other = camp.admin.post("/api/events", json={"name": "가상 소풍", "held_on": str(today() - timedelta(days=2))}).json()["id"]
    staff.put(f"/api/events/{other}/me", json={"meals": []})
    camp.round()
    assert any("가상 소풍" in todo["title"] for todo in staff.get("/api/todos").json())
    folders = list(world.events.folders)
    assert camp.admin.delete(f"/api/events/{other}").status_code == 200
    assert [event["id"] for event in camp.admin.get("/api/events").json()["events"]] == [camp.event]
    assert world.events.folders == folders and len(folders) == 2  # 드라이브의 폴더는 그대로 둔다.
    assert not any("가상 소풍" in todo["title"] for todo in staff.get("/api/todos").json())
    assert camp.admin.delete(f"/api/events/{other}").status_code == 404
