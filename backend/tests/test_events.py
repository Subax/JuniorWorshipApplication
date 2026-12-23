from dataclasses import replace

from conftest import World


def test_event_gets_a_folder_and_first_tasks(world: World) -> None:
    admin = world.client()
    body = {"name": "겨울캠프", "held_on": "2027-01-22"}
    assert admin.post("/api/events", json=body).status_code == 201
    assert admin.post("/api/events", json=body).status_code == 409
    assert list(world.events.folders) == ["270122_겨울캠프"]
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
