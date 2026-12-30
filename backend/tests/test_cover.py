"""선생님 일정과 대타: 못 오는 날의 순서와 반을 가능한 선생님 한 사람이 맡는다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import cover, duties
from app.deps import today
from app.folders import upcoming_sunday
from conftest import World

DAY = upcoming_sunday(today()) + timedelta(weeks=2)


def ok(response: Any) -> Any:
    assert response.is_success, response.text
    return response.json()


class Team:
    def __init__(self, world: World) -> None:
        self.world, self.admin = world, world.client()
        ok(self.admin.put("/api/settings/modules", json={"on": ["roster"]}))
        self.clients: dict[str, TestClient] = {}
        for name in ("a", "b", "c", "d"):
            self.clients[name] = world.client(name, "teacher")
        self.ids = {name: client.get("/api/me").json()["id"] for name, client in self.clients.items()}
        with world.pool.connection() as conn:
            conn.execute("update teachers set serves = false where login_id = 'admin'")

    def give(self, kind: str, name: str) -> None:
        with self.world.pool.connection() as conn:
            duties.fill(conn, today())
            conn.execute("update duties set teacher_id = %s, swap_wanted = false where held_on = %s and kind = %s", (self.ids[name], DAY, kind))

    def away(self, name: str, day: date = DAY) -> None:
        ok(self.clients[name].post("/api/cover/away", json={"held_on": str(day)}))

    def todos(self, client: TestClient) -> list[str]:
        return [todo["title"] for todo in client.get("/api/todos").json()]

    def requests(self, name: str) -> list[Any]:
        return list(ok(self.clients[name].get("/api/cover"))["requests"])


@pytest.fixture
def team(world: World) -> Team:
    return Team(world)


PRAYER = f"{DAY.month}월 {DAY.day}일 기도 대타 요청"


def test_an_absence_asks_everyone_who_can_come(team: Team) -> None:
    team.give("prayer", "a"), team.give("notice", "b")
    team.away("c")
    assert team.requests("d") == []
    team.away("a")
    # b는 같은 날 광고를 맡았고 c는 못 온다.
    assert {name: team.todos(client) for name, client in team.clients.items()} == {"a": [], "b": [], "c": [], "d": [PRAYER]}
    [request] = team.requests("d")
    assert (request["kind"], request["held_on"], request["can_take"]) == ("prayer", str(DAY), True)
    path = f"/api/cover/duties/{DAY}/prayer/take"
    refused = team.clients["c"].post(path)
    assert refused.status_code == 409 and "못 오는 날" in refused.json()["detail"]
    ok(team.clients["d"].post(path))
    assert team.requests("d") == [] and team.todos(team.clients["d"]) == []
    mine = [duty for duty in team.clients["a"].get("/api/duties").json() if duty["held_on"] == str(DAY) and duty["kind"] == "prayer"]
    assert [duty["teacher"] for duty in mine] == ["d 선생님"]


@pytest.mark.parametrize("kind", ["duty", "class"])
def test_only_the_first_of_many_simultaneous_answers_wins(team: Team, kind: str) -> None:
    team.give("notice", "a"), team.give("prayer", "a")
    if kind == "class":
        make_class(team, "a")
    team.away("a")
    found = [request for request in team.requests("b") if (request["kind"] == "homeroom") == (kind == "class")][0]
    path = f"/api/cover/classes/{found['id']}/take" if kind == "class" else f"/api/cover/duties/{DAY}/prayer/take"
    with ThreadPoolExecutor(3) as threads:
        answers = [each.status_code for each in threads.map(lambda name: team.clients[name].post(path), ("b", "c", "d"))]
    assert sorted(answers) == [200, 409, 409]


def make_class(team: Team, *homeroom: str) -> int:
    room = ok(team.admin.post("/api/classes", json={"name": "가상 1반"}))["id"]
    ok(team.admin.put(f"/api/classes/{room}", json={"name": "가상 1반", "teacher_ids": [team.ids[name] for name in homeroom]}))
    child = ok(team.admin.post("/api/students", json={"name": "가상 하늘", "grade": 3, "consent_signed_on": "2026-12-01"}))["id"]
    ok(team.admin.put(f"/api/students/{child}/class", json={"class_id": room}))
    return int(room)


def test_a_class_needs_cover_only_when_every_homeroom_is_away(team: Team) -> None:
    make_class(team, "a", "b")
    team.give("prayer", "c"), team.give("notice", "d")
    team.away("a")
    assert team.requests("c") == []
    team.away("b")
    [request] = [each for each in team.requests("c") if each["kind"] == "homeroom"]
    assert request["name"] == "가상 1반 담임" and request["can_take"]
    ok(team.clients["c"].post(f"/api/cover/classes/{request['id']}/take"))
    [request] = team.requests("c")
    assert (request["mine"], request["taken_name"], request["can_take"]) == (True, "c 선생님", False)
    # 맡은 사람도 못 오게 되면 다시 빈자리가 된다. 대타를 맡아도 아이 문서는 열리지 않는다.
    child = team.admin.get("/api/students").json()[0]["id"]
    assert team.clients["c"].get(f"/api/children/{child}").status_code == 403
    team.away("c")
    assert next(each for each in team.requests("d") if each["kind"] == "homeroom")["can_take"]


def test_cancelling_an_absence_withdraws_the_requests(team: Team) -> None:
    make_class(team, "a")
    team.give("prayer", "a"), team.give("notice", "b")
    team.away("a")
    assert len(team.requests("d")) == 2 and len(team.todos(team.clients["d"])) == 2
    ok(team.clients["a"].delete(f"/api/cover/away/{DAY}"))
    assert team.requests("d") == [] and team.todos(team.clients["d"]) == []
    assert ok(team.clients["a"].get("/api/cover"))["mine"] == []


def test_the_admin_hears_when_nobody_can_come(team: Team) -> None:
    team.give("prayer", "a"), team.give("notice", "b")
    for name in ("c", "d", "a"):
        team.away(name)
    # 두 순서를 맡은 b만 남아 요청할 사람이 없다.
    title = f"{DAY.month}월 {DAY.day}일 기도 대타를 찾지 못했습니다"
    assert team.todos(team.admin) == [title]
    ok(team.clients["d"].delete(f"/api/cover/away/{DAY}"))
    assert team.todos(team.admin) == [] and team.todos(team.clients["d"]) == [PRAYER]
    # 사흘 앞까지 아무도 맡지 않으면 다시 알린다.
    with team.world.pool.connection() as conn:
        cover.sync(conn, DAY - timedelta(days=3))
    assert team.todos(team.admin) == [title]


def test_new_duties_skip_teachers_who_are_away(team: Team) -> None:
    far = upcoming_sunday(today()) + timedelta(weeks=5)
    for name in ("a", "b", "c"):
        team.away(name, far)
    with team.world.pool.connection() as conn:
        conn.execute("delete from duties")
        duties.fill(conn, today())
        found = conn.execute("select distinct teacher_id from duties where held_on = %s", (far,)).fetchall()
    assert found == [{"teacher_id": team.ids["d"]}]


def test_bad_days_and_the_tablet(team: Team, world: World) -> None:
    teacher = team.clients["a"]
    for day in (DAY + timedelta(days=1), upcoming_sunday(today()) - timedelta(weeks=1), DAY + timedelta(weeks=60)):
        assert teacher.post("/api/cover/away", json={"held_on": str(day)}).status_code == 422
    assert teacher.post("/api/cover/classes/999/take").status_code == 409
    assert world.client("tablet", "tablet").get("/api/cover").status_code == 403
    ok(team.admin.put("/api/settings/modules", json={"on": []}))
    assert teacher.get("/api/cover").status_code == 403
