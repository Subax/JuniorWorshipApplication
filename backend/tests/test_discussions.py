from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api_discussions import discussion_router
from conftest import World

PEOPLE = ("kim", "lee", "park", "choi", "jung")
TEXTS = {name: f"{name}의 비밀 생각" for name in PEOPLE}


@pytest.fixture
def team(world: World) -> dict[str, TestClient]:
    """선생님 다섯 명. kim은 관리자이고 토론을 연다. lee가 결정한다."""
    clients = {name: world.client(name, role="admin" if name == "kim" else "teacher") for name in PEOPLE}
    turn_on(clients["kim"])
    return clients


def turn_on(admin: TestClient) -> None:
    assert admin.put("/api/settings/modules", json={"on": ["discussion"]}).status_code == 200


def ok(response: Any) -> Any:
    assert response.status_code in (200, 201), response.text
    return response.json()


def start(team: dict[str, TestClient], mode: str = "meeting") -> str:
    body = {"question": "겨울캠프 둘째 날 저녁에 무엇을 할까요?", "limits": ["실내에서 진행"], "mode": mode, "decider_id": 2}
    talk = ok(team["kim"].post("/api/discussions", json=body))
    assert talk["stage"] == 1
    base = f"/api/discussions/{talk['id']}"
    assert ok(team["kim"].post(f"{base}/next"))["stage"] == 2
    return base


def write_all(team: dict[str, TestClient], base: str) -> None:
    for name, client in team.items():
        ok(client.post(f"{base}/cards", json={"text": TEXTS[name]}))


def finish_all(team: dict[str, TestClient], base: str) -> None:
    for client in team.values():
        ok(client.put(f"{base}/done", json={"done": True}))


def reply_all(team: dict[str, TestClient], base: str) -> None:
    for client in team.values():
        ok(client.post(f"{base}/draw"))
    for name, client in team.items():
        for card in ok(client.get(base))["cards"]:
            if not card["mine"]:
                ok(client.put(f"{base}/cards/{card['id']}/reply", json={"text": f"{name}의 의견"}))


def to_voting(team: dict[str, TestClient]) -> str:
    base = start(team)
    write_all(team, base)
    finish_all(team, base)
    reply_all(team, base)
    assert ok(team["kim"].get(base))["stage"] == 4
    return base


def time_passes(world: World) -> None:
    with world.pool.connection() as conn:
        conn.execute("update discussions set due_at = now() - interval '1 second'")


def test_the_module_is_closed_until_it_is_turned_on(world: World) -> None:
    admin = world.client()
    refused = admin.get("/api/discussions")
    assert refused.status_code == 403 and "사용하지 않는 기능" in refused.json()["detail"]
    assert admin.get("/api/tablet/poll").status_code == 403
    turn_on(admin)
    assert ok(admin.get("/api/discussions")) == []


def test_from_the_question_to_a_registered_trial(team: dict[str, TestClient]) -> None:
    base = to_voting(team)
    kim, lee = team["kim"], team["lee"]
    cards = {card["text"]: card["id"] for card in ok(kim.get(base))["cards"]}
    talk = ok(kim.post(f"{base}/bundle", json={"cards": [cards[TEXTS["kim"]], cards[TEXTS["lee"]]]}))
    assert sorted(len(idea["cards"]) for idea in talk["ideas"]) == [1, 1, 1, 2]
    idea = {text: next(i["id"] for i in talk["ideas"] if cards[text] in i["cards"]) for text in cards}
    favourite, second = idea[TEXTS["kim"]], idea[TEXTS["park"]]
    for client in team.values():
        ok(client.put(f"{base}/votes", json={"ideas": [favourite]}))
    seen = ok(lee.put(f"{base}/votes", json={"ideas": [favourite, second]}))
    assert seen["votes_left"] == 1 and {i["votes"] for i in seen["ideas"]} == {None}
    ok(lee.put(f"{base}/ideas/{second}/place", json={"good": 80, "easy": 30}))
    assert lee.post(f"{base}/decision", json={"idea": second, "reason": "너무 이름"}).status_code == 409
    assert team["park"].post(f"{base}/votes/close").status_code == 409

    talk = ok(kim.post(f"{base}/votes/close"))
    assert talk["voters"] == 5
    assert [(i["id"], i["votes"], i["top"]) for i in talk["ideas"][:3]] == [(favourite, 5, True), (second, 1, True), (talk["ideas"][2]["id"], 0, False)]
    assert (talk["ideas"][1]["good"], talk["ideas"][1]["easy"]) == (80, 30)
    talk = ok(team["choi"].post(f"{base}/ideas/{favourite}/worries", json={"text": "비가 오면 진행하기 어려움"}))
    assert talk["ideas"][0]["worries"] == ["비가 오면 진행하기 어려움"]
    assert team["choi"].post(f"{base}/ideas/{talk['ideas'][3]['id']}/worries", json={"text": "걱정"}).status_code == 409

    assert kim.post(f"{base}/decision", json={"idea": second, "reason": "내가 정함"}).status_code == 409
    assert lee.post(f"{base}/decision", json={"idea": second, "reason": " "}).status_code == 422
    talk = ok(lee.post(f"{base}/decision", json={"idea": second, "reason": "준비 시간이 짧음"}))
    assert talk["stage"] == 5
    assert talk["decision"] == {"idea": second, "reason": "준비 시간이 짧음", "against_votes": True}

    plan = {"title": "토요일에 두 반만 먼저 해 보기", "owner_id": 3, "due_on": "2099-01-09", "look_for": "아이들이 서로 이름을 부르는지"}
    talk = ok(kim.put(f"{base}/plan", json=plan))
    assert talk["finished"] and talk["plan"]["owner"] == "park 선생님"
    [todo] = ok(team["park"].get("/api/todos"))
    assert "두 반만 먼저" in todo["title"] and todo["href"] == f"#/discussions/{talk['id']}"
    assert ok(kim.get("/api/todos")) == []
    ok(kim.put("/api/settings/modules", json={"on": []}))
    assert ok(team["park"].get("/api/todos")) == [] and ok(team["park"].get("/api/today"))["todos"] == []
    turn_on(kim)

    # 맡을 사람을 바꾸면 할 일도 옮겨 간다. 돌아보기를 마치면 사라진다.
    ok(kim.put(f"{base}/plan", json={**plan, "owner_id": 4}))
    assert ok(team["park"].get("/api/todos")) == [] and len(ok(team["choi"].get("/api/todos"))) == 1
    assert ok(kim.put(f"{base}/review", json={"result": "fix", "note": "시간을 줄이기"}))["plan"]["result"] == "fix"
    assert ok(team["choi"].get("/api/todos")) == []
    assert ok(kim.get("/api/discussions"))[0]["result"] == "fix"

    # 뽑히지 않은 카드는 비슷한 질문을 쓸 때 다시 나온다.
    found = ok(kim.get("/api/discussions/seeds", params={"like": "여름캠프 저녁에는 무엇을 할까요?"}))
    assert {seed["text"] for seed in found} == {TEXTS[name] for name in PEOPLE if name != "park"}
    assert ok(kim.get("/api/discussions/seeds", params={"like": "교재 주문 방법"})) == []


def every_answer(client: TestClient, base: str, card: str) -> Iterator[str]:
    """2단계에서 부를 수 있는 모든 주소의 응답. 거절된 응답도 확인한다."""
    left = {(method, route.path_regex) for route in discussion_router().routes for method in route.methods}  # type: ignore[attr-defined]
    talk_id = int(base.rsplit("/", 1)[1])
    text, idea = {"text": "바꾸기"}, card
    for method, path, body in (
        ("GET", "/api/discussions", None), ("GET", base, None), ("GET", "/api/discussions/seeds", None),
        ("GET", "/api/discussions/seeds?like=비밀 생각", None), ("GET", "/api/discussions/teachers", None),
        ("GET", "/api/discussions/perspectives", None), ("GET", "/api/today", None), ("GET", "/api/todos", None),
        ("POST", "/api/discussions", {"question": "새 질문", "mode": "days"}),
        ("GET", "/api/tablet/poll", None), ("POST", f"/api/tablet/poll/{talk_id}", {"choice": 0}),
        ("PUT", base, {"question": "바꾸기", "mode": "days"}), ("DELETE", base, None),
        ("POST", f"{base}/next", None), ("POST", f"{base}/extend", None), ("POST", f"{base}/cards", text),
        ("PUT", f"{base}/cards/{card}", text), ("DELETE", f"{base}/cards/{card}", None),
        ("PUT", f"{base}/cards/{card}/reply", text), ("POST", f"{base}/draw", None),
        ("POST", f"{base}/bundle", {"cards": [card]}), ("PUT", f"{base}/votes", {"ideas": [idea]}),
        ("PUT", f"{base}/ideas/{idea}/place", {"good": 1, "easy": 1}), ("POST", f"{base}/votes/close", None),
        ("POST", f"{base}/ideas/{idea}/worries", text), ("POST", f"{base}/decision", {"idea": idea, "reason": "이유"}),
        ("PUT", f"{base}/plan", {"title": "일", "owner_id": 1, "due_on": "2099-01-01", "look_for": "확인"}),
        ("PUT", f"{base}/review", {"result": "keep"}), ("POST", f"{base}/poll/close", None),
        ("PUT", f"{base}/poll", {"options": [{"emoji": "⭐", "label": "별"}] * 3}),
        ("PUT", f"{base}/done", {"done": False}),
    ):
        left = {each for each in left if each[0] != method or not each[1].match(path.split("?")[0])}
        yield client.request(method, path, json=body).text
    assert not left, "빠뜨린 주소가 있음"


def test_no_answer_contains_another_card_while_writing(world: World, team: dict[str, TestClient]) -> None:
    base = start(team)
    ok(team["choi"].post(f"{base}/cards", json={"text": TEXTS["choi"]}))
    with world.pool.connection() as conn:
        row = conn.execute("select id from cards").fetchone()
        assert row is not None
    for client in (team["lee"], team["jung"]):
        for answer in every_answer(client, base, str(row["id"])):
            assert TEXTS["choi"] not in answer and str(row["id"]) not in answer
    talk = ok(team["park"].get(base))
    assert talk["stage"] == 2 and talk["cards"] == [] and talk["hidden_cards"] == 3


def test_names_appear_only_in_the_last_stage(team: dict[str, TestClient]) -> None:
    base = to_voting(team)
    [idea, *_] = ok(team["lee"].get(base))["ideas"]
    for client in team.values():
        assert "선생님" not in client.get(base).text
    ok(team["kim"].post(f"{base}/votes/close"))
    talk = ok(team["lee"].post(f"{base}/decision", json={"idea": idea["id"], "reason": "가장 쉬움"}))
    assert talk["names"]["decider"] == "lee 선생님" and talk["decision"]["against_votes"] is False
    assert {card["by"] for card in talk["cards"]} == {f"{name} 선생님" for name in PEOPLE}


def test_cards_are_delivered_evenly_and_never_to_their_writer(world: World, team: dict[str, TestClient]) -> None:
    base = start(team)
    write_all(team, base)
    finish_all(team, base)
    for client in team.values():
        talk = ok(client.post(f"{base}/draw"))
        assert [card["mine"] for card in talk["cards"]].count(False) == 2
        assert ok(client.post(f"{base}/draw"))["cards"] == talk["cards"]
        assert talk["hidden_cards"] == 2
    with world.pool.connection() as conn:
        counts = conn.execute("select count(*)::int as n from card_deliveries group by card_id").fetchall()
        assert conn.execute("select 1 from card_deliveries d join cards c on c.id = d.card_id and c.teacher_id = d.teacher_id").fetchone() is None
    assert len(counts) == 5 and max(row["n"] for row in counts) <= 3


def test_time_moves_the_stage_only_when_there_is_a_card(world: World, team: dict[str, TestClient]) -> None:
    base = start(team)
    assert team["kim"].post(f"{base}/next").status_code == 409
    time_passes(world)
    assert ok(team["kim"].get(base))["stage"] == 2
    assert ok(team["kim"].post(f"{base}/extend"))["stage"] == 2
    ok(team["kim"].post(f"{base}/cards", json={"text": "별 보며 걷기"}))
    time_passes(world)
    assert ok(team["lee"].get("/api/discussions"))[0]["stage"] == 3
    # 의견이 없는 카드가 남아 있으면 시간이 끝나도 자동으로 넘어가지 않고, 진행하는 사람이 넘긴다.
    time_passes(world)
    talk = ok(team["kim"].get(base))
    assert (talk["stage"], talk["can_go_on"]) == (3, True)
    assert team["park"].post(f"{base}/next").status_code == 409
    assert ok(team["kim"].post(f"{base}/next"))["stage"] == 4


@pytest.mark.parametrize(("mode", "minutes"), [("meeting", 5), ("days", 1440)])
def test_stage_time_follows_the_mode(world: World, team: dict[str, TestClient], mode: str, minutes: int) -> None:
    start(team, mode)
    with world.pool.connection() as conn:
        row = conn.execute("select round(extract(epoch from due_at - now()) / 60)::int as left from discussions").fetchone()
    assert row == {"left": minutes}


def test_a_question_needs_a_decider_before_it_starts(team: dict[str, TestClient]) -> None:
    kim = team["kim"]
    body: dict[str, Any] = {"question": "질문", "mode": "meeting", "limits": ["하나", "둘", "셋", "넷"]}
    assert kim.post("/api/discussions", json=body).status_code == 422
    talk = ok(kim.post("/api/discussions", json={**body, "limits": [], "people": [3]}))
    assert talk["people"] == 2 and talk["draft"]["people"] == [1, 3]
    base = f"/api/discussions/{talk['id']}"
    assert kim.post(f"{base}/next").status_code == 409
    assert ok(kim.put(base, json={**body, "limits": [], "decider_id": 2}))["people"] == 5
    assert ok(kim.post(f"{base}/next"))["draft"] is None
    assert team["lee"].delete(base).status_code == 403
    ok(kim.delete(base))
    assert kim.get(base).status_code == 404


def test_student_names_and_phone_numbers_are_not_saved(world: World, team: dict[str, TestClient]) -> None:
    kim = team["kim"]
    kim.post("/api/students", json={"name": "김하나", "grade": 3, "consent_signed_on": "2026-12-01"})
    base = start(team)
    for text in ("김하나가 좋아할 놀이", "010-0000-1234로 연락"):
        refused = kim.post(f"{base}/cards", json={"text": text})
        assert refused.status_code == 422 and "저장하지 않았습니다" in refused.json()["detail"]
    talk = ok(kim.post(f"{base}/cards", json={"text": "하나가 좋아할 놀이"}))
    assert "하나가" in talk["warning"] and len(talk["cards"]) == 1


def test_children_choose_on_the_tablet_and_only_counts_are_kept(world: World, team: dict[str, TestClient]) -> None:
    kim, tablet = team["kim"], world.client("tablet", role="tablet")
    options = [{"emoji": "🌙", "label": "밤 산책"}, {"emoji": "🎵", "label": "노래"}, {"emoji": "🎲", "label": "놀이"}]
    base = start(team)
    assert kim.put(f"{base}/poll", json={"options": options}).status_code == 409
    base = to_voting(team)
    assert tablet.get("/api/tablet/poll").json() is None
    ok(kim.put(f"{base}/poll", json={"options": options}))
    poll = ok(tablet.get("/api/tablet/poll"))
    assert poll == {"id": int(base.rsplit("/", 1)[1]), "options": options}
    for choice in (1, 1, 2):
        assert ok(tablet.post(f"/api/tablet/poll/{poll['id']}", json={"choice": choice})) == {"ok": True}
    assert ok(kim.post(f"{base}/poll/close"))["poll"]["counts"] == [0, 2, 1]
    assert tablet.post(f"/api/tablet/poll/{poll['id']}", json={"choice": 0}).status_code == 409
    assert tablet.get(base).status_code == 403
    with world.pool.connection() as conn:
        assert conn.execute("select 1 from audit.access_log l join teachers t on t.id = l.teacher_id where t.role = 'tablet'").fetchone() is None


def test_perspective_cards_change_in_settings(team: dict[str, TestClient]) -> None:
    kim = team["kim"]
    assert len(ok(kim.get("/api/discussions/perspectives"))) == 8
    cards = [{"name": "비 오는 날", "question": "비가 오면 어떻게 할까요?"}]
    ok(kim.put("/api/settings/perspectives", json={"cards": cards}))
    assert ok(team["lee"].get("/api/discussions/perspectives")) == cards
