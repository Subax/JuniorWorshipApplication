"""선생님 일정과 대타: 못 오는 날의 순서와 반을 가능한 선생님 한 사람이 맡는다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import api, api_safety, cover, duties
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


def make_class(team: Team, *homeroom: str, called: str = "가상 1반") -> int:
    room = ok(team.admin.post("/api/classes", json={"name": called}))["id"]
    ok(team.admin.put(f"/api/classes/{room}", json={"name": called, "teacher_ids": [team.ids[name] for name in homeroom]}))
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


def test_a_homeroom_teacher_may_take_another_class_too(team: Team) -> None:
    """담임에게는 먼저 요청하지 않지만, 두 반을 함께 맡겠다고 직접 누를 수 있다."""
    make_class(team, "a"), make_class(team, "b", called="가상 2반")
    team.give("prayer", "c"), team.give("notice", "d")
    team.away("a")
    assert [each["can_take"] for name in ("a", "b", "c") for each in team.requests(name)] == [False, True, True]
    assert [ok(team.clients[name].get("/api/cover"))["my_classes"] for name in ("b", "c")] == [["가상 2반"], []]
    assert team.todos(team.clients["b"]) == [] and len(team.todos(team.clients["c"])) == 1
    [request] = team.requests("b")
    ok(team.clients["b"].post(f"/api/cover/classes/{request['id']}/take"))
    assert [each["mine"] for each in team.requests("b")] == [True] and team.todos(team.clients["c"]) == []


def test_taking_can_be_undone(team: Team) -> None:
    make_class(team, "a")
    team.give("prayer", "a"), team.give("notice", "b")
    team.away("a")
    room = next(each for each in team.requests("c") if each["kind"] == "homeroom")
    path = f"/api/cover/classes/{room['id']}/take"
    ok(team.clients["c"].post(path))
    assert team.clients["d"].delete(path).status_code == 409
    ok(team.clients["c"].delete(path))
    assert team.clients["c"].delete(path).status_code == 409
    again = next(each for each in team.requests("d") if each["kind"] == "homeroom")
    assert (again["taken_name"], again["can_take"]) == (None, True) and len(team.todos(team.clients["d"])) == 2
    # 순서의 대타도 원래 선생님의 요청으로 돌아간다.
    duty = f"/api/cover/duties/{DAY}/prayer/take"
    assert team.clients["d"].delete(duty).status_code == 409
    ok(team.clients["d"].post(duty))
    assert team.clients["c"].delete(duty).status_code == 409
    ok(team.clients["d"].delete(duty))
    [prayer] = [each for each in team.clients["a"].get("/api/duties").json() if (each["held_on"], each["kind"]) == (str(DAY), "prayer")]
    assert (prayer["teacher"], prayer["swap_wanted"]) == ("a 선생님", True)
    assert next(each for each in team.requests("d") if each["kind"] == "prayer")["can_take"]


def test_an_away_teacher_cannot_take_a_duty_from_the_home_screen(team: Team) -> None:
    team.give("prayer", "a"), team.give("notice", "b")
    team.away("c")
    ok(team.clients["a"].post(f"/api/duties/{DAY}/prayer/swap", json={"wanted": True}))
    refused = team.clients["c"].post(f"/api/duties/{DAY}/prayer/take")
    assert refused.status_code == 409 and "못 오는 날" in refused.json()["detail"]
    ok(team.clients["d"].post(f"/api/duties/{DAY}/prayer/take"))


def cover_today(team: Team, room: int, name: str | None, day: date | None = None) -> None:
    with team.world.pool.connection() as conn:
        conn.execute(
            """insert into class_covers (held_on, class_id, taken_by) values (%s, %s, %s)
               on conflict (held_on, class_id) do update set taken_by = excluded.taken_by""",
            (day or today(), room, team.ids[name] if name else None),
        )


def test_the_cover_sees_the_class_only_on_that_day(team: Team, monkeypatch: pytest.MonkeyPatch) -> None:
    ok(team.admin.put("/api/settings/modules", json={"on": ["roster", "safety", "care"]}))
    room = make_class(team, "a")
    child = ok(team.admin.get("/api/students"))[0]["id"]
    other = ok(team.admin.post("/api/students", json={"name": "가상 바다", "grade": 3, "consent_signed_on": "2026-12-01"}))["id"]
    ok(team.admin.put(f"/api/children/{child}/fields/safety/allergies", json={"before": None, "after": ["땅콩"]}))
    ok(team.admin.put(f"/api/children/{child}/fields/safety/emergency_contacts", json={"before": None, "after": ["할머니 010-0000-1002"]}))
    c = team.clients["c"]

    def cards(client: TestClient = c) -> list[Any]:
        return [card["id"] for card in ok(client.get("/api/safety/cards"))]

    def mine(client: TestClient = c, day: date | None = None) -> list[int]:
        return [row["id"] for row in ok(client.get(f"/api/attendance?held_on={day or today()}")) if row["mine"]]

    assert (cards(), mine(), ok(c.get("/api/me"))["covering"]) == ([], [], None)
    # 다른 날짜의 대타와 다른 반의 대타로는 열리지 않는다.
    cover_today(team, room, "c", today() + timedelta(days=7)), cover_today(team, room, "c", today() - timedelta(days=7))
    empty = ok(team.admin.post("/api/classes", json={"name": "가상 2반"}))["id"]
    cover_today(team, empty, "c")
    assert (cards(), mine(), mine(day=today() - timedelta(days=7))) == ([], [], [])
    assert c.get(f"/api/safety/cards/{child}").status_code == 403

    cover_today(team, room, "c")
    [card] = ok(c.get("/api/safety/cards"))
    assert (card["id"], card["allergies"], card["emergency_contacts"], card["cover"]) == (child, ["땅콩"], ["할머니 010-0000-1002"], True)
    assert mine() == [child] and ok(c.get("/api/me"))["covering"] == "가상 1반, 가상 2반"
    single = ok(c.get(f"/api/safety/cards/{child}"))
    assert single["allergies"] == ["땅콩"] and "incidents" not in single
    # 열람 기록은 번호로 남는다.
    with team.world.pool.connection() as conn:
        logs = conn.execute("select target from access_log where action = '안전 카드 조회' and teacher_id = %s order by id desc limit 2", (team.ids["c"],))
        assert [row["target"] for row in logs] == [str(child), str(child)]
    # 아이 문서, 사고 기록, 결석 돌봄, 다른 반의 아이는 열지 않는다.
    assert c.get(f"/api/children/{child}").status_code == c.get(f"/api/safety/cards/{child}/incidents").status_code == 403
    assert c.get(f"/api/safety/cards/{other}").status_code == 403
    assert c.post(f"/api/care/{child}/contacts", json={"kind": "absence"}).status_code == 403
    assert "가상 하늘" not in c.get("/api/care").text and cards(team.clients["d"]) == mine(team.clients["d"]) == []

    # 한국 시각으로 날이 바뀌면 닫힌다.
    for module in (api, api_safety):
        monkeypatch.setattr(module, "today", lambda: today() + timedelta(days=1))
    assert (cards(), mine(), mine(day=today()), ok(c.get("/api/me"))["covering"]) == ([], [], [], None)
    assert c.get(f"/api/safety/cards/{child}").status_code == 403
    monkeypatch.undo()
    # 취소한 대타와 끈 기능에서도 닫힌다.
    assert cards() == [child]
    ok(team.admin.put("/api/settings/modules", json={"on": ["safety"]}))
    assert (cards(), mine()) == ([], [])
    ok(team.admin.put("/api/settings/modules", json={"on": ["safety", "roster"]}))
    cover_today(team, room, None)
    assert (cards(), mine()) == ([], []) and c.get(f"/api/safety/cards/{child}").status_code == 403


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
