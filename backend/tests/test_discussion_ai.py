"""토론의 AI 제안: 의견 추가가 끝난 뒤에만, 이름 없이, 적용은 사람이 한다."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from ai_help import FakeModel, Given, ok, turn_on
from conftest import World
from test_discussions import PEOPLE, TEXTS, start, to_voting, write_all


@pytest.fixture
def team(world: World) -> dict[str, TestClient]:
    world.ai_model = FakeModel()
    clients = {name: world.client(name, role="admin" if name == "kim" else "teacher") for name in PEOPLE}
    turn_on(clients["kim"], "discussion", "wiki")
    return clients


def test_suggestions_open_after_the_replies(world: World, team: dict[str, TestClient]) -> None:
    fake = world.ai_model
    assert isinstance(fake, FakeModel)
    base = start(team)
    write_all(team, base)
    for path in ("bundles", "question", "summary"):
        refused = team["kim"].post(f"{base}/ai/{path}", json={})
        assert refused.status_code == 409 and not any(text in refused.text for text in TEXTS.values())
    assert fake.requests == []

    base = to_voting(team)

    def bundles(given: Given) -> Any:
        assert [each["종류"] for each in given] == ["카드"] * 5 + ["토론의 질문"]
        return {"bundles": [{"cards": [1, 2], "reason": "비슷함"}, {"cards": [2, 3], "reason": "겹침"}, {"cards": [4], "reason": "한 장"}, {"cards": [4, 9], "reason": "없음"}]}

    fake.answer = bundles
    before = ok(team["lee"].get(base))["ideas"]
    found = ok(team["lee"].post(f"{base}/ai/bundles"))
    assert found["label"] == "AI 제안" and [len(each["cards"]) for each in found["bundles"]] == [2]
    assert ok(team["lee"].get(base))["ideas"] == before
    assert len(ok(team["lee"].post(f"{base}/bundle", json={"cards": found["bundles"][0]["cards"]}))["ideas"]) == 4
    fake.answer = lambda given: {"question": "비가 오면 어떻게 할까요?"}
    assert ok(team["park"].post(f"{base}/ai/question"))["question"] == "비가 오면 어떻게 할까요?"
    assert "선생님" not in "".join(request.content for request in fake.requests)
    ok(team["kim"].post(f"{base}/votes/close"))
    assert team["park"].post(f"{base}/ai/question").status_code == 409


def test_a_finished_discussion_becomes_an_idea_draft(world: World, team: dict[str, TestClient]) -> None:
    fake, kim = world.ai_model, team["kim"]
    assert isinstance(fake, FakeModel)
    base = to_voting(team)
    [idea, *_] = ok(kim.post(f"{base}/votes/close"))["ideas"]
    ok(team["lee"].post(f"{base}/decision", json={"idea": idea["id"], "reason": "준비가 쉬움"}))
    assert kim.post(f"{base}/ai/summary", json={}).status_code == 409
    ok(kim.put(f"{base}/plan", json={"title": "별 보며 걷기", "owner_id": 3, "due_on": "2099-01-09", "look_for": "즐거워하는지"}))
    assert team["park"].post(f"{base}/ai/summary", json={}).status_code == 409
    fake.answer = lambda given: {
        "title": "별 보며 걷기",
        "sentences": [{"section": "내용", "text": "별 보며 걷기를 해 봅니다", "sources": [1]}, {"section": "내용", "text": "지어낸 말", "sources": []}],
    }
    draft_id = ok(kim.post(f"{base}/ai/summary", json={}))["draft_id"]
    draft = ok(kim.get(f"/api/wiki/drafts/{draft_id}"))
    assert (draft["dropped"], draft["left"], draft["pages"][0]["kind"]) == (1, 0, "idea")
    assert "선생님" not in fake.requests[-1].content
    [page] = ok(kim.post(f"/api/wiki/drafts/{draft_id}/save"))["pages"]
    assert ok(kim.get(f"/api/wiki/pages/{page}"))["sources"][0]["kind"] == "discussion"
    ok(kim.put("/api/settings/modules", json={"on": ["discussion"]}))
    assert "위키" in kim.post(f"{base}/ai/summary", json={}).json()["detail"]


def test_the_leader_opens_and_fixes_the_own_draft(world: World, team: dict[str, TestClient]) -> None:
    """토론을 이끈 담임은 자기가 만든 초안을 열고 고친다. 위키에 저장하는 일은 교역자와 행사 담당이 한다."""
    lee, kim, park = team["lee"], team["kim"], team["park"]
    base = to_voting(team)
    [idea, *_] = ok(lee.post(f"{base}/votes/close"))["ideas"]
    ok(lee.post(f"{base}/decision", json={"idea": idea["id"], "reason": "준비가 쉬움"}))
    ok(lee.put(f"{base}/plan", json={"title": "별 보며 걷기", "owner_id": 3, "due_on": "2099-01-09", "look_for": "즐거워하는지"}))
    draft_id = ok(lee.post(f"{base}/ai/summary", json={"by_hand": True}))["draft_id"]
    path = f"/api/wiki/drafts/{draft_id}"
    draft = ok(lee.get(path))
    assert draft["can_save"] is False and ok(kim.get(path))["can_save"] is True
    assert [each["id"] for each in ok(lee.get("/api/wiki"))["drafts"]] == [draft_id] and ok(park.get("/api/wiki"))["drafts"] == []
    note = ok(lee.post("/api/wiki/sources", json={"title": "직접 아는 내용", "text": "가상 놀이터에서 해 봄"}))["id"]
    draft = ok(lee.post(f"{path}/sentences", json={"page": 0, "section": "내용", "text": "가상 놀이터에서 걷습니다", "sources": [note]}))
    sentence = draft["pages"][0]["sentences"][0]["id"]
    ok(lee.put(f"{path}/sentences/{sentence}", json={"keep": True, "text": "가상 놀이터를 걷습니다"}))
    ok(lee.put(f"{path}/pages/0", json={"title": "밤에 걷기"}))
    assert lee.post(f"{path}/save").status_code == 403
    for method, where, body in (
        ("GET", path, None), ("PUT", f"{path}/sentences/{sentence}", {"keep": False}), ("PUT", f"{path}/pages/0", {"title": "다른 제목"}),
        ("DELETE", path, None), ("POST", "/api/wiki/sources", {"title": "가", "text": "나"}),
    ):
        assert park.request(method, where, json=body).status_code == 403, where
    [page] = ok(kim.post(f"{path}/save"))["pages"]
    assert ok(kim.get(f"/api/wiki/pages/{page}"))["title"] == "밤에 걷기"
    assert lee.get(path).status_code == 404
