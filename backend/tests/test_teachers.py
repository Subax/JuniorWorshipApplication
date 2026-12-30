"""선생님 계정: 역할에 따른 권한, 비밀번호 재설정, 사용 중지, 마지막 관리자 보호."""

import threading
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from app import teachers
from app.deps import today
from conftest import PASSWORD, World

VISIT = {"type": "심방", "date": "2026-12-20", "text": "2월에 이사 예정", "next": None}
NEW = "new-virtual-password"
OWN = "own-virtual-password"


def change(client: TestClient, teacher: int, **values: Any) -> int:
    body = {"google_email": None, "admin": False, "roles": [], "my_password": PASSWORD, **values}
    return client.put(f"/api/teachers/{teacher}/powers", json=body).status_code


def write(client: TestClient, teacher: int, **values: Any) -> int:
    return client.put(f"/api/teachers/{teacher}", json={"name": "가상 선생님", "phone": None, "serves_from": None, "serves_until": None, **values}).status_code


def account(client: TestClient, teacher: int) -> dict[str, Any]:
    [found] = [row for row in client.get("/api/teachers?stopped=true").json() if row["id"] == teacher]
    return dict(found)


def after(days: int) -> str:
    return str(today() + timedelta(days=days))


def who(client: TestClient) -> int:
    return int(client.get("/api/me").json()["id"])


def test_roles_decide_who_edits_and_everyone_reads_visit_records(world: World) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    child = admin.post("/api/students", json={"name": "가상 하늘", "grade": 1, "consent_signed_on": "2026-12-01"}).json()["id"]
    admin.post(f"/api/children/{child}/records", json=VISIT)
    room = admin.post("/api/classes", json={"name": "하늘반"}).json()["id"]
    admin.put(f"/api/students/{child}/class", json={"class_id": room})
    me = who(teacher)

    def edits() -> bool:
        page = teacher.get(f"/api/children/{child}")
        assert page.status_code == 200 and "이사" in page.text
        added = teacher.post(f"/api/children/{child}/records", json=VISIT)
        assert page.json()["can_edit"] == (added.status_code == 201)
        return added.status_code == 201

    for roles, expected in (([], False), (["broadcast", "events"], False), (["homeroom"], False), (["pastor", "broadcast"], True)):
        assert change(admin, me, roles=roles) == 200
        assert teacher.get("/api/me").json()["roles"] == sorted(roles)
        assert edits() is expected
    change(admin, me, roles=["broadcast"])
    assert not edits()
    # 담당 반을 정하면 담임이 되고, 담임을 해제하면 수정이 바로 닫힌다.
    admin.put(f"/api/classes/{room}", json={"name": "하늘반", "teacher_ids": [me]})
    assert teacher.get("/api/me").json()["roles"] == ["broadcast", "homeroom"]
    assert edits()
    change(admin, me, roles=["broadcast"])
    assert not edits()
    # 교역자도 내보내기와 설정은 할 수 없다.
    change(admin, me, roles=["pastor"])
    assert teacher.post(f"/api/children/{child}/exports", json={"format": "json"}).status_code == 403
    assert teacher.get("/api/settings").status_code == 403
    teacher.post("/api/student-screen")
    assert teacher.get("/api/me").json()["roles"] == []


def test_the_last_admin_stays(world: World) -> None:
    admin, other = world.client(), world.client("park", "teacher")
    me, second = who(admin), who(other)
    assert change(admin, me, admin=False) == 409
    assert admin.post(f"/api/teachers/{me}/stop").status_code == 409
    assert admin.get("/api/me").json()["role"] == "admin"
    assert change(admin, second, admin=True) == 200
    assert change(admin, me, admin=False) == 200
    assert admin.get("/api/teachers").status_code == 403
    assert other.post(f"/api/teachers/{second}/stop").status_code == 409


def test_two_admins_cannot_remove_each_other_at_once(world: World) -> None:
    clients = [world.client(), world.client("second", "admin")]
    ids = [who(client) for client in clients]
    results: list[int] = []
    threads = [threading.Thread(target=lambda c=c, i=i: results.append(change(c, i))) for c, i in zip(clients, reversed(ids), strict=True)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    with world.pool.connection() as conn:
        assert conn.execute("select count(*)::int as n from teachers where role = 'admin'").fetchone() == {"n": 1}
    assert results.count(200) == 1


def test_stopping_ends_the_session_and_keeps_the_name(world: World) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    me = who(teacher)
    admin.get("/api/duties")
    assert admin.post(f"/api/teachers/{me}/stop").status_code == 200
    assert teacher.get("/api/me").status_code == 401
    assert world.visitor().post("/api/login", json={"login_id": "park", "password": PASSWORD}).status_code == 401
    assert me not in [row["id"] for row in admin.get("/api/teachers").json()]
    [stopped] = [row for row in admin.get("/api/teachers?stopped=true").json() if not row["active"]]
    assert stopped["id"] == me
    assert me not in {duty["teacher_id"] for duty in admin.get("/api/duties").json()}
    admin.post(f"/api/teachers/{me}/resume")
    assert world.client("park", "teacher").get("/api/me").status_code == 200


def test_password_reset_logs_out_other_devices(world: World) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    assert admin.post(f"/api/teachers/{who(teacher)}/password", json={"password": "short", "my_password": PASSWORD}).status_code == 422
    assert admin.post(f"/api/teachers/{who(teacher)}/password", json={"password": NEW, "my_password": PASSWORD}).status_code == 200
    assert teacher.get("/api/me").status_code == 401
    assert teacher.post("/api/login", json={"login_id": "park", "password": NEW}).status_code == 200
    # 관리자가 정해 준 비밀번호는 본인이 먼저 바꾼다.
    assert teacher.put("/api/me/password", json={"password": OWN}).status_code == 200

    other = world.visitor()
    other.post("/api/login", json={"login_id": "park", "password": OWN})
    assert teacher.put("/api/me/password", json={"current": "wrong", "password": PASSWORD}).status_code == 403
    assert teacher.put("/api/me/password", json={"current": OWN, "password": PASSWORD}).status_code == 200
    assert (teacher.get("/api/me").status_code, other.get("/api/me").status_code) == (200, 401)


def test_accounts_reject_a_used_google_address(world: World) -> None:
    admin = world.client(google_email="a@virtual.test")
    teacher = who(world.client("park", "teacher"))
    assert change(admin, teacher, google_email="A@virtual.test") == 409
    assert change(admin, 999) == 409


def test_first_steps_and_text_size_follow_the_teacher(world: World) -> None:
    phone = world.client("park", "teacher")
    assert phone.get("/api/me/screen").json() == {"text_size": "normal", "steps": [], "classes": [], "next_step": "profile"}
    phone.put("/api/me/screen", json={"step": "profile"})
    phone.put("/api/me/screen", json={"step": "profile"})
    phone.put("/api/me/screen", json={"text_size": "large", "step": "text_size"})
    tablet = world.client("park", "teacher")
    assert tablet.get("/api/me/screen").json() == {
        "text_size": "large", "steps": ["profile", "text_size"], "classes": [], "next_step": "practice",
    }
    assert tablet.put("/api/me/screen", json={"step": "practice"}).json()["next_step"] is None
    assert tablet.put("/api/me/screen", json={"text_size": "tiny"}).status_code == 422


def test_registered_tablets_are_not_teachers(world: World) -> None:
    admin = world.client()
    before = admin.get("/api/teachers").json()
    admin.post("/api/devices", json={"name": "1층 입구"})
    assert admin.get("/api/teachers").json() == before


def test_an_account_needs_only_the_basic_information(world: World) -> None:
    admin = world.client()
    body = {
        "name": "가상 새봄", "login_id": "spring", "password": NEW, "phone": "010-0000-0000",
        "serves_from": "2020-03-01", "serves_until": "", "my_password": PASSWORD,
    }
    assert admin.post("/api/teachers", json={**body, "phone": "02-000-0000"}).status_code == 422
    assert admin.post("/api/teachers", json={**body, "serves_until": "2020-02-01"}).status_code == 422
    new = admin.post("/api/teachers", json=body).json()["id"]
    saved = account(admin, new)
    assert (saved["phone"], saved["serves_from"], saved["serves_until"], saved["active"]) == ("01000000000", "2020-03-01", None, True)
    # 이미 섬기던 선생님에게는 웰컴 마니또를 연결하지 않는다.
    assert admin.get("/api/today").json()["greetings"] == []
    assert write(admin, new, name="가상 여름", phone="", serves_from=after(-30), serves_until=after(30)) == 200
    saved = account(admin, new)
    assert (saved["name"], saved["phone"], saved["serves_until"], saved["role"]) == ("가상 여름", None, after(30), "teacher")
    assert write(world.client("park", "teacher"), new) == 403
    # 업데이트 전에 열어 둔 화면은 번호와 기간을 보내지 않는다. 지우지 않고 거절한다.
    assert admin.put(f"/api/teachers/{new}", json={"name": "가상 가을", "admin": False, "roles": []}).status_code == 422
    assert account(admin, new) == saved


def test_a_phone_written_by_the_admin_is_not_consent_to_alerts(world: World) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    me = who(teacher)
    write(admin, me, phone="01000000000")
    assert teacher.get("/api/me/alerts").json() == {"phone": "01000000000", "allowed": False}
    teacher.put("/api/me/alerts", json={"phone": "01000000000"})
    write(admin, me, phone="010 0000 0000")
    assert teacher.get("/api/me/alerts").json()["allowed"] is True
    write(admin, me, phone="01000000001")
    assert teacher.get("/api/me/alerts").json() == {"phone": "01000000001", "allowed": False}
    teacher.put("/api/me/alerts", json={"phone": "01000000001"})
    assert write(admin, me, phone=None) == 200
    assert teacher.get("/api/me/alerts").json() == {"phone": None, "allowed": False}


def test_the_account_stops_the_day_after_the_service_ends(world: World) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    me = who(teacher)
    admin.get("/api/duties")
    assert write(admin, me, serves_until=after(0)) == 200
    # 마지막 날 뒤의 순서는 다른 선생님에게 돌아간다.
    assert me not in {duty["teacher_id"] for duty in admin.get("/api/duties").json() if duty["held_on"] > after(0)}
    with world.pool.connection() as conn:
        teachers.end_services(conn, today())
        assert teacher.get("/api/me").status_code == 200
    with world.pool.connection() as conn:
        teachers.end_services(conn, today() + timedelta(days=1))
    assert teacher.get("/api/me").status_code == 401
    assert account(admin, me)["active"] is False
    # 지난 날짜를 적으면 바로 중지되고, 다시 사용하면 지난 종료일은 비운다.
    admin.post(f"/api/teachers/{me}/resume")
    assert account(admin, me)["serves_until"] == after(0)
    write(admin, me, serves_until=after(-1))
    assert account(admin, me)["active"] is False
    admin.post(f"/api/teachers/{me}/resume")
    assert (account(admin, me)["active"], account(admin, me)["serves_until"]) == (True, None)
    # 저절로 중지된 기록에는 사람이 없다.
    with world.pool.connection() as conn:
        log = conn.execute("select teacher_id from audit.access_log where action = '교사 사용 중지' and target = %s order by id", (str(me),))
        assert [row["teacher_id"] for row in log] == [None, who(admin)]


def test_the_last_admin_stays_after_the_service_ends(world: World) -> None:
    admin = world.client()
    me = who(admin)
    assert write(admin, me, serves_until=after(-1)) == 409
    assert write(admin, me, serves_until=after(1)) == 200
    with world.pool.connection() as conn:
        teachers.end_services(conn, today() + timedelta(days=2))
    assert admin.get("/api/me").status_code == 200


def test_moving_the_first_day_moves_the_welcome_alert(world: World) -> None:
    admin = world.client()
    body = {"name": "가상 새봄", "login_id": "spring", "password": NEW, "serves_from": after(7), "my_password": PASSWORD}
    new = admin.post("/api/teachers", json=body).json()["id"]
    when = "select due_at from alerts where key like 'manito-meet:%' order by key"
    with world.pool.connection() as conn:
        before = [row["due_at"] for row in conn.execute(when)]
    write(admin, new, serves_from=after(14))
    with world.pool.connection() as conn:
        assert [row["due_at"] for row in conn.execute(when)] == [at + timedelta(days=7) for at in before] != []
    write(admin, new, serves_from=after(-7))
    with world.pool.connection() as conn:
        assert conn.execute(when).fetchall() == []
