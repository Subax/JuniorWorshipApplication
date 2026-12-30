"""역할별 화면: 관리자가 끈 화면은 메뉴와 홈에서 사라지고 서버도 열지 않는다. 숨기기만 하며, 원래의 권한보다 넓히지 못한다."""

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import screens, todos
from app.config import BACKEND
from conftest import PASSWORD, World, enroll
from test_addresses import ask, guards

EVERYTHING = ["care", "captions", "discussion", "drive", "events", "lesson", "orders", "roster", "safety", "sound", "weekly", "wiki"]


def hide(admin: TestClient, /, **hidden: list[str]) -> dict[str, list[str]]:
    answer = admin.put("/api/settings/screens", json={"hidden": hidden})
    assert answer.status_code == 200, answer.text
    return dict(answer.json()["hidden"])


@pytest.fixture
def admin(world: World) -> TestClient:
    admin = world.client()
    assert admin.put("/api/settings/modules", json={"on": EVERYTHING}).status_code == 200
    return admin


def teacher(world: World, *roles: str) -> TestClient:
    client = world.client("-".join(roles) or "none", "teacher")
    body = {"my_password": PASSWORD, "admin": False, "roles": roles}
    assert world.client().put(f"/api/teachers/{client.get('/api/me').json()['id']}/powers", json=body).status_code == 200
    return client


def closed(client: TestClient) -> set[str]:
    return set(client.get("/api/me").json()["closed"])


def refused(client: TestClient, method: str, path: str) -> bool:
    answer = client.request(method, path)
    return answer.status_code == 403 and answer.json()["detail"] == screens.CLOSED


def for_teachers(world: World) -> set[tuple[str, str]]:
    """관리자가 아닌 선생님이 쓰는 주소."""
    return {address for address, names in guards(world).items() if "_teacher" in names and "_admin" not in names}


def test_every_address_belongs_to_a_screen(world: World) -> None:
    """새 주소를 만들면 screens.ADDRESSES에서 어느 화면의 것인지 정해야 통과한다. 모든 선생님에게 늘 열어 둘 주소는 빈 값으로 적는다."""
    asked = for_teachers(world)
    assert {address for address in asked if screens.owners(*address) is None} == set()
    paths = {path for _, path in guards(world)} | {f"{method} {path}" for method, path in guards(world)}
    unused = {given for given in screens.ADDRESSES if not any(path == given or path.startswith(f"{given}/") for path in paths)}
    assert unused == set()
    assert {screen for owners in screens.ADDRESSES.values() for screen in owners} == set(screens.SCREENS)


def test_the_screens_are_the_ones_in_the_menu() -> None:
    menu = (BACKEND.parent / "frontend/src/menu.tsx").read_text(encoding="utf-8")
    found = list(re.finditer(r'route: "([^"]*)",\s*name: "[^"]*",\s*icon:', menu))
    pages = {}
    for page, after in zip(found, [*found[1:], None], strict=True):
        body = menu[page.end() : after.start() if after else None].split("];\n")[0]
        if "admin: true" in body or "inner: true" in body or page[1] in ("", "settings"):
            continue
        roles = re.search(r"roles: \[([^\]]*)\]", body)
        pages[page[1]] = set(re.findall(r'"(\w+)"', roles[1])) if roles else set(screens.ROLES)
    assert pages == {screen: set(roles) for screen, roles in screens.SCREENS.items()}


def test_nothing_changes_until_an_admin_hides_a_screen(world: World, admin: TestClient) -> None:
    assert admin.get("/api/settings").json()["values"]["screens"] == {"hidden": {role: [] for role in screens.ROLES}}
    kim = teacher(world)
    assert closed(kim) == {"captions", "sound", "orders", "weekly"}
    assert closed(teacher(world, "homeroom")) == closed(teacher(world, "broadcast")) == {"orders", "weekly"}
    assert closed(teacher(world, "events")) == {"weekly"}
    assert closed(teacher(world, "pastor")) == closed(admin) == set()
    # 표에 적은 역할이 실제 권한과 같은지, 숨기지 않았을 때 이 표가 막는 주소는 없는지 확인한다.
    shut = closed(kim)
    for method, path in for_teachers(world):
        if owners := screens.owners(method, path):
            if shut.issuperset(owners):
                assert ask(kim, (method, path)) == 403, path
            assert not refused(kim, method, re.sub(r"\{[^}]*\}", "1", path)), path


def test_the_server_refuses_every_address_of_a_hidden_screen(world: World, admin: TestClient) -> None:
    lee = teacher(world, "homeroom")
    hide(admin, homeroom=list(screens.SCREENS))
    assert closed(lee) == set(screens.SCREENS)
    for address in for_teachers(world):
        if screens.owners(*address):
            assert ask(lee, address) == 403, address
            assert ask(admin, address) != 403, address
        elif address[0] == "GET":
            assert ask(lee, address) in (200, 404), address
    assert refused(lee, "GET", "/api/students") and refused(lee, "PUT", "/api/attendance/1")
    # 홈과 내 설정은 끌 수 없다.
    for path in ("/api/today", "/api/me", "/api/me/screen", "/api/todos", "/api/duties"):
        assert lee.get(path).status_code == 200, path
    # 번호만 바꾼 주소와 관리자의 주소도 그대로 막힌다.
    assert refused(lee, "GET", "/api/photos/1/view.jpg") and lee.get("/api/settings").status_code == 403


def test_a_shared_address_stays_open_while_one_of_its_screens_is_open(world: World, admin: TestClient) -> None:
    child = enroll(admin, "가상 하늘", 3, 0)
    lee = teacher(world, "events")

    def only(*open_: str) -> None:
        hide(admin, events=[screen for screen in screens.SCREENS if screen not in open_])

    only("orders")
    assert [student["id"] for student in lee.get("/api/students").json()] == [child]
    assert lee.get("/api/events").status_code == 200 and refused(lee, "GET", f"/api/children/{child}")
    assert refused(lee, "POST", "/api/students") and refused(lee, "GET", "/api/calendar?year=2026")
    only("attendance")
    assert refused(lee, "GET", "/api/students") and lee.get("/api/attendance?held_on=2026-12-20").status_code == 200
    only("review")
    assert refused(lee, "GET", "/api/gallery?by=date") and lee.get("/api/photos/1/view.jpg").status_code == 404


def test_one_open_role_is_enough_and_no_role_is_its_own_setting(world: World, admin: TestClient) -> None:
    both, one, plain = teacher(world, "homeroom", "events"), teacher(world, "homeroom"), teacher(world)
    hide(admin, homeroom=["talents", "drive"], events=["drive", "orders"])
    assert {"talents", "drive"} <= closed(one)
    assert "talents" not in closed(both) and {"drive", "orders"} <= closed(both)
    assert not {"talents", "drive"} & closed(plain)
    hide(admin, none=["talents"])
    assert "talents" in closed(plain) and "talents" not in closed(one)
    assert refused(plain, "GET", "/api/talents") and one.get("/api/talents").status_code == 200


def test_the_setting_only_hides(world: World, admin: TestClient) -> None:
    """켤 수 없는 화면을 켜거나, 관리자의 화면과 홈, 내 설정을 넣어도 달라지지 않는다."""
    plain = teacher(world)
    kept = hide(admin, none=["talents", "connections", "settings", "", "없는 화면"], admin=["talents"])
    assert kept == {**{role: [] for role in screens.ROLES}, "none": ["talents"]}
    for path in ("/api/orders/offers", "/api/captions", "/api/sound", "/api/weekly", "/api/settings", "/api/connections", "/api/teachers"):
        assert plain.get(path).status_code == 403, path
    assert closed(admin) == set() and admin.get("/api/talents").status_code == 200
    assert plain.put("/api/settings/screens", json={"hidden": {}}).status_code == 403
    assert admin.put("/api/settings/screens", json={"hidden": {"none": "talents"}}).status_code == 422


def test_a_change_is_recorded_and_undone(world: World, admin: TestClient) -> None:
    plain = teacher(world)
    hide(admin, none=["talents"])
    assert refused(plain, "GET", "/api/talents")
    [change] = admin.get("/api/settings/changes?key=screens").json()
    assert (change["name"], change["teacher"], change["after"]["hidden"]["none"]) == ("역할별 화면", "admin 선생님", ["talents"])
    assert admin.post(f"/api/settings/changes/{change['id']}/undo").status_code == 200
    assert plain.get("/api/talents").status_code == 200
    # 다른 교회에서 만든 묶음이 누가 무엇을 보는지 바꾸지 않는다.
    bundle: dict[str, Any] = admin.get("/api/settings/export").json()
    assert "screens" not in bundle["settings"]
    bundle["settings"]["screens"] = {"hidden": {"none": ["talents"]}}
    assert admin.post("/api/settings/import", json={"bundle": bundle, "apply": True}).status_code == 200
    assert "talents" not in closed(plain)


def test_the_home_leaves_out_hidden_screens(world: World, admin: TestClient) -> None:
    lee = teacher(world, "events")
    child = enroll(admin, "가상 하늘", 3, 0)
    lee.get("/api/today")  # 순서를 편성한다.
    with world.pool.connection() as conn:
        me = lee.get("/api/me").json()["id"]
        conn.execute("insert into newcomers (student_id, since) values (%s, '2026-12-20')", (child,))
        conn.execute("update duties set swap_wanted = true, teacher_id = (select id from teachers where login_id = 'admin')")
        todos.add(conn, "deposit", "입금", "입금 확인", "#/orders/deposits", "events")
        todos.add(conn, "idea", "토론", "해 볼 일", "#/discussions/1", me)
        todos.add(conn, "password", "계정", "비밀번호 변경", "#/settings", me)

    def titles(client: TestClient) -> set[str]:
        assert client.get("/api/todos").json() == client.get("/api/today").json()["todos"]
        return {todo["title"] for todo in client.get("/api/todos").json()}

    today = lee.get("/api/today").json()
    assert today["newcomers"] == 1 and today["swaps"] != []
    assert titles(lee) == {"입금 확인", "해 볼 일", "비밀번호 변경"} and "입금 확인" not in titles(admin)
    hide(admin, events=["orders", "discussions", "newcomers", "review", "worship"])
    today = lee.get("/api/today").json()
    assert (today["newcomers"], today["photo_questions"], today["swaps"]) == (0, 0, [])
    assert titles(lee) == {"비밀번호 변경"}
    # 볼 사람이 없어진 역할의 할 일은 관리자가 받는다.
    assert "입금 확인" in titles(admin)
    [waiting] = [todo["id"] for todo in admin.get("/api/todos").json() if todo["title"] == "입금 확인"]
    assert admin.post(f"/api/todos/{waiting}/done").status_code == 200
    assert "입금 확인" not in titles(admin)


def test_tablets_and_the_outside_server_stay_the_same(world: World, admin: TestClient) -> None:
    child = enroll(admin, "가상 하늘", 3, 0)
    code = admin.post("/api/devices", json={"name": "1층 입구"}).json()["code"]
    tablet, lent = world.visitor(), teacher(world)
    assert tablet.post("/api/devices/register", json={"code": code}).status_code == 200
    hide(admin, **{role: list(screens.SCREENS) for role in screens.ROLES})
    lent.post("/api/student-screen")
    for client in (tablet, lent):
        assert closed(client) == set()
        assert client.get("/api/textbook").status_code == 200
        assert [student["id"] for student in client.get("/api/tablet/students?grade=3").json()] == [child]
        ticket = client.post("/api/tablet/enter", json={"student_id": child}).json()["ticket"]
        assert client.get(f"/api/tablet/talents/{child}", headers={"x-ticket": ticket}).status_code == 200
    assert world.guardian().get("/api/church").status_code == 200
