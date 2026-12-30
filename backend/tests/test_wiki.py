"""주니어 위키. 통과 기준: 가상 행사 세 건을 정리했을 때 근거 없는 문장 0건, 저장된 아이 이름 0건."""

import re
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import wiki, wiki_check, wiki_facts
from app.ai import TASKS, Desk, ModelError
from app.config import AiSettings
from app.db import Row
from app.documents import SHEET
from ai_help import FakeModel, Given, ok, turn_on
from conftest import World
from demo.try_ai import SAMPLES, sources_of
from test_drive import workbook

NAMES = ("김하나", "박두리")
RECORDS: dict[int, Row] = {}


@pytest.fixture
def admin(world: World, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """행사 모듈의 기록은 가짜로 넣는다. 가상 행사 세 건이 있다."""
    monkeypatch.setattr("app.event_record.record", lambda conn, event_id: RECORDS[event_id])
    world.ai_model = FakeModel()
    client = world.client()
    turn_on(client, "wiki", "discussion")
    RECORDS.clear()
    with world.pool.connection() as conn:
        for name in NAMES:
            conn.execute("insert into students (name, first_grade_year, consent_signed_on) values (%s, 2024, '2026-12-01')", (name,))
        for sample in SAMPLES:
            row = conn.execute(
                "insert into events (name, held_on, folder_id) values (%s, %s, %s) returning id",
                (sample.record["name"], sample.record["starts_on"], sample.record["name"]),
            ).fetchone()
            assert row is not None
            reviews = [{"id": row["id"] * 10 + n, "question": "좋았던 점", "text": text} for n, text in enumerate(sample.reviews)]
            RECORDS[row["id"]] = {**sample.record, "reviews": reviews}
    return client


def model(world: World) -> FakeModel:
    assert isinstance(world.ai_model, FakeModel)
    return world.ai_model


def said(text: str, sources: list[int], section: str = "좋았던 점") -> dict[str, Any]:
    return {"section": section, "text": text, "sources": sources}


def changed(kind: str, title: str, section: str, text: str, sources: list[int], old: str = "") -> dict[str, Any]:
    return {"kind": kind, "title": title, "section": section, "text": text, "sources": sources, "old": old}


def draft(client: TestClient, event_id: int, **more: Any) -> Any:
    keys = [each["key"] for each in ok(client.get(f"/api/wiki/events/{event_id}/materials"))["materials"] if each["on"]]
    return ok(client.post(f"/api/wiki/events/{event_id}/draft", json={"materials": keys, **more}))


def settle_all(client: TestClient, found: Any) -> Any:
    for page in found["pages"]:
        for each in page["sentences"]:
            if each["state"] == "open":
                found = ok(client.put(f"/api/wiki/drafts/{found['id']}/sentences/{each['id']}", json={"keep": True}))
    return found


def note(client: TestClient, text: str) -> int:
    return int(ok(client.post("/api/wiki/sources", json={"title": "직접 아는 내용", "text": text}))["id"])


def add_page(client: TestClient, kind: str, title: str, *sentences: tuple[str, str], links: list[int] | None = None) -> Any:
    source = note(client, " ".join(text for _, text in sentences) or title)
    body = {"kind": kind, "title": title, "sentences": [said(text, [source], section) for section, text in sentences], "links": links or []}
    return ok(client.post("/api/wiki/pages", json=body))


def careless(given: Given) -> Any:
    """후기의 문장을 옮기면서 일부러 잘못을 섞는 AI."""
    reviews = [each for each in given if each["종류"] == "후기"]
    good = [said(re.split(r"(?<=\.) ", each["글"].split("\n", 1)[1])[0], [each["번호"]]) for each in reviews]
    first = reviews[0]["번호"]
    return {
        "sentences": [
            *good,
            said("근거가 없는 문장입니다", []),
            said("없는 자료를 가리키는 문장입니다", [99]),
            said("맞는 번호와 없는 번호를 섞은 문장입니다", [first, 0]),
            said("참석한 아이는 777명이었습니다", [first]),
            said("모두 아흔아홉 명이 왔습니다", [1]),
            said("김하나와 박두리가 가장 즐거워했습니다", [first, first + 1]),
            said("두리가 울어서 010-1234-5678로 연락했습니다", [first]),
            said("우주 비행사가 방문했습니다", [1], "쓴 아이디어"),
        ],
        "changes": [
            changed("idea", "가상 놀이", "내용", "김하나가 좋아한 놀이입니다", [first]),
            changed("idea", "가상 놀이", "목록", "항목이 맞지 않는 문장입니다", [first]),
            changed("place", "가상상회", "정보", "가상상회에서 간식을 샀습니다", [1]),
            changed("supply", "담요", "목록", "근거 없는 준비물입니다", []),
        ],
    }


def test_three_events_leave_no_unfounded_sentence_and_no_child_name(world: World, admin: TestClient) -> None:
    model(world).answer = careless
    for sample, event_id in zip(SAMPLES, RECORDS, strict=True):
        # 후기를 쓴 선생님이 아이 이름을 적은 경우.
        RECORDS[event_id]["reviews"][1]["text"] += " 김하나도 좋아했고 두리에게도 권했습니다."
        found = draft(admin, event_id)
        assert found["dropped"] == 5
        reasons = {each["text"]: each["reasons"] for page in found["pages"] for each in page["sentences"]}
        assert "number" in reasons["참석한 아이는 777명이었습니다"] and "number" in reasons["모두 아흔아홉 명이 왔습니다"]
        assert "name" in reasons["[이름]와 [이름]가 가장 즐거워했습니다"]
        assert "basis" in reasons["우주 비행사가 방문했습니다"]
        assert "single" in reasons[re.split(r"(?<=\.) ", sample.reviews[2])[0]]
        assert found["left"] > 0
        assert admin.post(f"/api/wiki/drafts/{found['id']}/save").status_code == 409
        # 사람이 모두 '맞음'을 눌러도 근거 없는 문장과 이름은 들어가지 않는다.
        settle_all(admin, found)
        ok(admin.post(f"/api/wiki/drafts/{found['id']}/save"))
    with world.pool.connection() as conn:
        pages = conn.execute("select * from wiki_revisions").fetchall()
        known = {row["id"] for row in conn.execute("select id from wiki_sources")}
        stored = "".join(
            row["text"]
            for table in ("wiki_revisions", "wiki_drafts", "wiki_sources", "wiki_checks", "todos", "ai_uses")
            for row in conn.execute(f"select t::text as text from {table} t").fetchall()  # type: ignore[arg-type]
        )
    assert len([page for page in pages if page["facts"]]) == 3
    sentences = [each for page in pages for each in page["sentences"]]
    assert len(sentences) > 20
    assert [each for each in sentences if not each["sources"] or set(each["sources"]) - known] == []
    assert not re.search(r"하나|두리|1234", stored) and "777명" in stored
    assert not re.search(r"하나|두리|1234", model(world).sent)


def test_the_numbers_come_from_the_record(world: World, admin: TestClient) -> None:
    [first, *_] = RECORDS
    found = draft(admin, first, by_hand=True)
    assert model(world).requests == []
    [page] = found["pages"]
    assert page["title"] == "2026 가상 겨울캠프" and page["sentences"] == []
    [page_id] = ok(admin.post(f"/api/wiki/drafts/{found['id']}/save"))["pages"]
    saved = ok(admin.get(f"/api/wiki/pages/{page_id}"))
    assert {each["name"]: each["value"] for each in saved["summary"]} == {
        "날짜": "2026-01-23부터 2026-01-24까지", "장소": "가상 푸른숲 수련원", "인원": "아이 42명, 선생님 9명",
        "식사 인원": "첫날 저녁 50명, 둘째 날 아침 48명", "비용": "수입 600,000원, 지출 600,000원", "지출 내역": "식비 480,000원, 간식 120,000원",
    }
    assert "| 인원 | 아이 42명, 선생님 9명 |" in saved["body"]


@pytest.mark.parametrize(
    ("text", "different"),
    [
        ("아이 42명과 선생님 9명이 갔습니다", False), ("모두 51명이 갔습니다", False), ("모두 쉰한 명이 갔습니다", False), ("쉰 명이 저녁을 먹었습니다", False),
        ("식비는 48만 원입니다", False), ("식비는 사십팔만 원입니다", False), ("2일 동안 진행했습니다", False), ("1월 23일에 출발했습니다", False),
        ("보물 30개를 숨겼습니다", False), ("사명을 배우고 구원을 전했습니다", False), ("하나님의 말씀을 들었습니다", False),
        ("43명이 갔습니다", True), ("식비는 47만 원입니다", True), ("마흔세 명이 갔습니다", True), ("보물 31개를 숨겼습니다", True), ("2월에 갔습니다", True),
    ],
)
def test_numbers_are_compared_with_the_record(text: str, different: bool) -> None:
    facts = wiki_facts.facts(SAMPLES[0].record)
    assert wiki_facts.differs(text, facts, ["보물 30개를 숨김"]) is different


def test_a_draft_changes_related_pages_and_links_them(world: World, admin: TestClient) -> None:
    old = add_page(admin, "place", "가상 푸른숲 수련원", ("정보", "방이 따뜻합니다"))
    add_page(admin, "idea", "관계없는 노래", ("내용", "후렴을 반복합니다"))

    def answer(given: Given) -> Any:
        [page] = [each for each in given if each["종류"] == "위키 페이지"]
        assert "방이 따뜻합니다" in page["글"]
        third = given[3]["번호"]
        return {
            "sentences": [said("조별 보물찾기의 반응이 좋았습니다", [2, 3]), said("위키 페이지를 근거로 쓴 문장입니다", [page["번호"]])],
            "changes": [
                changed("place", "가상 푸른숲 수련원", "정보", "방이 추워 담요가 필요합니다", [third], "방이 따뜻합니다"),
                changed("idea", "보물찾기", "내용", "조별 보물찾기는 처음 온 아이도 어울립니다", [2, 3]),
            ],
        }

    model(world).answer = answer
    found = draft(admin, 1)
    assert found["dropped"] == 1 and [page["kind"] for page in found["pages"]] == ["event", "place", "idea"]
    assert found["pages"][1]["page_id"] == old["id"] and found["pages"][1]["sentences"][0]["old"] == "방이 따뜻합니다"
    [todo] = ok(admin.get("/api/todos"))
    assert todo["href"] == f"#/wiki/drafts/{found['id']}"
    assert admin.post("/api/wiki/events/1/draft", json={}).status_code == 409
    settle_all(admin, found)
    ok(admin.post(f"/api/wiki/drafts/{found['id']}/save"))
    assert ok(admin.get("/api/todos")) == []

    contents = {each["kind"]: each["pages"] for each in ok(admin.get("/api/wiki"))["contents"]}
    event = ok(admin.get(f"/api/wiki/pages/{contents['event'][0]['id']}"))
    assert {link["title"] for link in event["links"]} == {"가상 푸른숲 수련원", "보물찾기"}
    place = ok(admin.get(f"/api/wiki/pages/{old['id']}"))
    assert [each["text"] for each in place["sentences"]] == ["방이 추워 담요가 필요합니다"] and place["revision"] == 2
    assert [link["title"] for link in place["linked_from"]] == ["2026 가상 겨울캠프"]

    # 실행 취소는 이전 내용으로 새 판본을 만든다. 원본은 그대로 남는다.
    ok(admin.post(f"/api/wiki/pages/{old['id']}/restore", json={"revision": 1}))
    place = ok(admin.get(f"/api/wiki/pages/{old['id']}"))
    assert (place["revision"], place["sentences"][0]["text"]) == (3, "방이 따뜻합니다")
    assert [row["change"] for row in ok(admin.get(f"/api/wiki/pages/{old['id']}/revisions"))] == ["1번째 저장 내용으로 복구", "초안의 내용 추가", "직접 작성"]
    ok(admin.post(f"/api/wiki/pages/{event['id']}/restore", json={"revision": 0}))
    assert admin.get(f"/api/wiki/pages/{event['id']}").status_code == 404
    again = draft(admin, 1, by_hand=True)
    assert ok(admin.post(f"/api/wiki/drafts/{again['id']}/save"))["pages"] == [event["id"]]
    assert ok(admin.get(f"/api/wiki/pages/{event['id']}"))["revision"] == 2


def test_undoing_a_save_brings_the_draft_back(world: World, admin: TestClient) -> None:
    old = add_page(admin, "place", "가상 푸른숲 수련원", ("정보", "방이 따뜻합니다"))
    model(world).answer = lambda given: {
        "sentences": [said("우주 비행사가 방문했습니다", [1]), said("모두 아흔아홉 명이 왔습니다", [1])],
        "changes": [changed("place", "가상 푸른숲 수련원", "정보", "방이 추워 담요가 필요합니다", [4], "방이 따뜻합니다")],
    }
    found = draft(admin, 1)
    base = f"/api/wiki/drafts/{found['id']}"
    [wrong, _] = found["pages"][0]["sentences"]
    ok(admin.put(f"{base}/sentences/{wrong['id']}", json={"keep": False}))
    found = settle_all(admin, ok(admin.get(base)))
    states = [each["state"] for page in found["pages"] for each in page["sentences"]]
    assert "out" in states and "done" in states
    assert admin.post(f"{base}/undo").status_code == 404
    pages = ok(admin.post(f"{base}/save"))["pages"]
    assert admin.get(base).status_code == 404

    again = ok(admin.post(f"{base}/undo"))
    assert again["left"] == 0 and [each["state"] for page in again["pages"] for each in page["sentences"]] == states
    assert ok(admin.get(f"/api/wiki/pages/{old['id']}"))["sentences"][0]["text"] == "방이 따뜻합니다"
    assert not {page["event_id"] for group in ok(admin.get("/api/wiki"))["contents"] for page in group["pages"]} - {None}
    assert [todo["href"] for todo in ok(admin.get("/api/todos"))] == [f"#/wiki/drafts/{found['id']}"]
    assert admin.post(f"{base}/undo").status_code == 404
    # 되살린 초안을 다시 저장할 수 있다. 그 뒤에 고친 페이지가 있으면 실행 취소로 지우지 않는다.
    assert ok(admin.post(f"{base}/save"))["pages"] == pages
    place = ok(admin.get(f"/api/wiki/pages/{old['id']}"))
    kept = [{key: each[key] for key in ("section", "text", "sources")} for each in place["sentences"]]
    ok(admin.put(f"/api/wiki/pages/{old['id']}", json={"title": place["title"], "revision": place["revision"], "sentences": kept}))
    refused = admin.post(f"{base}/undo")
    assert refused.status_code == 409 and "고쳤습니다" in refused.json()["detail"]


def test_undoing_a_second_wrap_keeps_the_first(world: World, admin: TestClient) -> None:
    """이미 정리한 행사를 다시 저장했다가 되돌리고 또 저장한다."""
    for _ in range(2):
        found = draft(admin, 1, by_hand=True)
        [page_id] = ok(admin.post(f"/api/wiki/drafts/{found['id']}/save"))["pages"]
    base = f"/api/wiki/drafts/{found['id']}"
    ok(admin.post(f"{base}/undo"))
    assert ok(admin.get(f"/api/wiki/pages/{page_id}"))["change"] == "1번째 저장 내용으로 복구"
    assert ok(admin.post(f"{base}/save"))["pages"] == [page_id]
    draft(admin, 1, by_hand=True)
    refused = admin.post(f"{base}/undo")
    assert refused.status_code == 409 and "초안" in refused.json()["detail"]


def test_a_masked_title_is_fixed_by_a_person(world: World, admin: TestClient) -> None:
    model(world).answer = lambda given: {
        "sentences": [], "changes": [changed("idea", "김하나가 알려 준 놀이", "내용", "앱 기록에 없는 새 놀이를 합니다", [1])],
    }
    found = settle_all(admin, draft(admin, 1))
    base = f"/api/wiki/drafts/{found['id']}"
    page = found["pages"][1]
    assert page["title"].startswith("[이름]") and page["ask"] == {"reason": "name", "page": None}
    assert (found["left"], found["titles_left"]) == (0, 1)
    refused = admin.post(f"{base}/save")
    assert refused.status_code == 409 and "제목" in refused.json()["detail"]
    for wrong in ("[이름]의 놀이", "박두리의 놀이", " "):
        assert admin.put(f"{base}/pages/1", json={"title": wrong}).status_code == 422
    assert admin.put(f"{base}/pages/7", json={"title": "놀이"}).status_code == 409
    found = ok(admin.put(f"{base}/pages/1", json={"title": "원을 만드는 놀이"}))
    assert found["titles_left"] == 0 and found["pages"][1]["ask"] is None
    pages = ok(admin.post(f"{base}/save"))["pages"]
    assert "원을 만드는 놀이" in [ok(admin.get(f"/api/wiki/pages/{page}"))["title"] for page in pages]


def test_a_similar_title_asks_before_making_a_second_page(world: World, admin: TestClient) -> None:
    old = add_page(admin, "idea", "조별 보물찾기", ("내용", "네 조로 나눕니다"))
    add_page(admin, "supply", "보물찾기 상자", ("목록", "상자 네 개"))
    model(world).answer = lambda given: {
        "sentences": [], "changes": [changed("idea", "보물찾기 놀이", "내용", "앱 기록에 없는 새 놀이를 합니다", [1])],
    }
    found = settle_all(admin, draft(admin, 1))
    base = f"/api/wiki/drafts/{found['id']}"
    asked = {"reason": "similar", "page": {"id": old["id"], "title": "조별 보물찾기"}}
    assert found["pages"][1]["ask"] == asked and admin.post(f"{base}/save").status_code == 409
    # 따로 두기
    apart = ok(admin.put(f"{base}/pages/1", json={"title": "보물찾기 놀이", "apart": True}))
    assert apart["titles_left"] == 0 and apart["pages"][1]["page_id"] is None
    assert ok(admin.put(f"{base}/pages/1", json={"title": "보물찾기 놀이"}))["pages"][1]["ask"] == asked
    # 합치기. 다른 종류의 페이지와는 합치지 않는다.
    assert admin.put(f"{base}/pages/1", json={"title": "보물찾기 놀이", "page_id": old["id"] + 1}).status_code == 409
    joined = ok(admin.put(f"{base}/pages/1", json={"title": "보물찾기 놀이", "page_id": old["id"]}))
    assert (joined["pages"][1]["title"], joined["pages"][1]["page_id"], joined["titles_left"]) == ("조별 보물찾기", old["id"], 0)
    assert old["id"] in ok(admin.post(f"{base}/save"))["pages"]
    page = ok(admin.get(f"/api/wiki/pages/{old['id']}"))
    assert [each["text"] for each in page["sentences"]] == ["네 조로 나눕니다", "앱 기록에 없는 새 놀이를 합니다"]
    assert len({group["kind"]: group["pages"] for group in ok(admin.get("/api/wiki"))["contents"]}["idea"]) == 1


def test_a_restored_sentence_asks_again(world: World, admin: TestClient) -> None:
    model(world).answer = lambda given: {"sentences": [said("우주 비행사가 방문했습니다", [1]), said("푸른숲 수련원에 갔습니다", [1])], "changes": []}
    found = draft(admin, 1)
    [doubt, sure] = found["pages"][0]["sentences"]
    assert (doubt["state"], sure["state"], found["left"]) == ("open", "ok", 1)

    def put(sentence: Any, **body: Any) -> tuple[str, int]:
        now = ok(admin.put(f"/api/wiki/drafts/{found['id']}/sentences/{sentence['id']}", json=body))
        return next(each["state"] for each in now["pages"][0]["sentences"] if each["id"] == sentence["id"]), now["left"]

    assert [put(doubt, keep=False), put(doubt, keep=False), put(doubt, keep=True)] == [("out", 0), ("out", 0), ("open", 1)]
    assert [put(sure, keep=False)[0], put(sure, keep=True)[0]] == ["out", "ok"]
    assert [put(doubt, keep=True), put(doubt, keep=False), put(doubt, keep=True)] == [("done", 0), ("out", 0), ("done", 0)]


def test_the_contents_name_the_event_of_a_page(world: World, admin: TestClient) -> None:
    found = draft(admin, 2, by_hand=True)
    ok(admin.post(f"/api/wiki/drafts/{found['id']}/save"))
    add_page(admin, "idea", "보물찾기", ("내용", "조별로 찾습니다"))
    pages = [page for group in ok(admin.get("/api/wiki"))["contents"] for page in group["pages"]]
    assert [page["event_id"] for page in pages] == [2, None]


def test_a_person_can_write_the_same_form_without_ai(world: World, admin: TestClient) -> None:
    world.ai_model = None
    admin = world.client()
    refused = admin.post("/api/wiki/events/1/draft", json={"materials": ["review:10"]})
    assert refused.status_code == 409 and "연결 키" in refused.json()["detail"]
    found = ok(admin.post("/api/wiki/events/1/draft", json={"materials": ["review:10"], "by_hand": True}))
    base, review = f"/api/wiki/drafts/{found['id']}", next(each["id"] for each in found["sources"] if each["kind"] == "review")
    new = {"page": 0, "section": "좋았던 점", "text": "보물찾기를 즐거워했습니다", "sources": [review]}
    for wrong in ({"sources": []}, {"sources": [9999]}, {"section": "없는 항목"}, {"text": "김하나가 즐거워했습니다"}, {"page": 5}):
        assert admin.post(f"{base}/sentences", json={**new, **wrong}).status_code == 422
    found = ok(admin.post(f"{base}/sentences", json=new))
    [sentence] = found["pages"][0]["sentences"]
    assert admin.put(f"{base}/sentences/{sentence['id']}", json={"keep": True, "sources": []}).status_code == 422
    ok(admin.put(f"{base}/sentences/{sentence['id']}", json={"keep": True, "text": "보물찾기가 즐거웠습니다"}))
    ok(admin.post(f"{base}/save"))
    [page] = ok(admin.get("/api/wiki/search", params={"q": "보물찾기"}))
    assert page["found"] == "보물찾기가 즐거웠습니다"


def test_pages_need_sources_and_keep_every_revision(world: World, admin: TestClient) -> None:
    source = note(admin, "담요는 창고에 있음")
    good = {"kind": "supply", "title": "겨울 준비물", "sentences": [said("담요는 창고에 있습니다", [source], "목록")]}
    for wrong in ([], [source, 9999]):
        assert admin.post("/api/wiki/pages", json={**good, "sentences": [said("담요", wrong, "목록")]}).status_code == 422
    page = ok(admin.post("/api/wiki/pages", json=good))
    base = f"/api/wiki/pages/{page['id']}"
    assert page["body"].startswith("# 겨울 준비물\n\n## 목록\n\n- 담요는 창고에 있습니다 [^1]") and "[^1]: 직접 작성" in page["body"]
    change = {"title": "겨울 준비물", "revision": 1, "sentences": [said("담요는 2층 창고에 있습니다", [source], "목록")]}
    assert ok(admin.put(base, json=change))["revision"] == 2
    assert admin.put(base, json=change).status_code == 409
    for text in ("박두리의 담요", "010-0000-0000로 연락"):
        assert admin.put(base, json={**change, "revision": 2, "sentences": [said(text, [source], "목록")]}).status_code == 422
    assert "두리가" in ok(admin.put(base, json={**change, "revision": 2, "sentences": [said("두리가 쓴 담요", [source], "목록")]}))["warning"]
    assert ok(admin.get(f"/api/wiki/sources/{source}"))["text"] == "담요는 창고에 있음"


def test_only_events_and_pastors_change_the_wiki(world: World, admin: TestClient) -> None:
    teacher = world.client("park", "teacher")
    page = add_page(admin, "idea", "보물찾기", ("내용", "조별로 찾습니다"))
    assert ok(teacher.get("/api/wiki"))["can_edit"] is False
    assert ok(teacher.get(f"/api/wiki/pages/{page['id']}"))["title"] == "보물찾기"
    for method, path in (
        ("GET", "events/1/materials"), ("POST", "events/1/draft"), ("POST", "pages"), ("PUT", f"pages/{page['id']}"), ("POST", "sources"),
        ("POST", f"pages/{page['id']}/restore"), ("GET", "check"), ("GET", "drafts/1"), ("POST", "drafts/1/save"), ("DELETE", "drafts/1"),
    ):
        assert teacher.request(method, f"/api/wiki/{path}", json={}).status_code == 403, path
    admin.put("/api/settings/modules", json={"on": []})
    assert teacher.get("/api/wiki").status_code == 403
    assert world.client("tablet", "tablet").post("/api/wiki/ask", json={"question": "질문"}).status_code == 403


def test_drive_documents_are_sources_only_without_names(world: World, admin: TestClient) -> None:
    folder, drive = SAMPLES[0].record["name"], world.events
    drive.put_file(folder, "준비 계획", data="담요를 미리 말립니다".encode())
    drive.put_file(folder, "결산", SHEET, workbook())
    drive.put_file(folder, "명단", data="조장 김하나".encode())
    drive.put_file(folder, "김하나 사진.jpg", "image/jpeg")
    drive.put_file(folder, "스캔", data=b"%PDF-1.4")
    listed = {each["title"]: each for each in ok(admin.get("/api/wiki/events/1/materials"))["materials"] if each["kind"] == "drive"}
    assert {title: each["problem"] is None for title, each in listed.items()} == {
        "준비 계획": True, "결산": True, "명단": True, "[이름] 사진.jpg": False, "스캔": True,
    }
    assert not any(each["on"] for each in listed.values())
    for bad in ("drive:명단", "drive:스캔", "drive:김하나 사진.jpg", "drive:없는 문서", "review:999"):
        refused = admin.post("/api/wiki/events/1/draft", json={"materials": [bad], "by_hand": True})
        assert refused.status_code == 409 and "조장" not in refused.text
    found = ok(admin.post("/api/wiki/events/1/draft", json={"materials": ["drive:준비 계획", "drive:결산"], "by_hand": True}))
    texts = {each["name"]: each["text"] for each in found["sources"]}
    assert texts["드라이브 문서: 준비 계획"] == "담요를 미리 말립니다" and "간식 | 150,000" in texts["드라이브 문서: 결산"]


def test_answers_come_with_pages(world: World, admin: TestClient) -> None:
    game = add_page(admin, "idea", "캠프 보물찾기", ("해 본 결과", "보물찾기의 반응이 가장 좋았습니다"))
    add_page(admin, "supply", "성탄 장식", ("목록", "별과 종이를 준비합니다"))
    model(world).answer = lambda given: {
        "sentences": [{"text": "보물찾기의 반응이 가장 좋았습니다", "sources": [1]}, {"text": "보물은 99개였습니다", "sources": [1]}, {"text": "근거 없음", "sources": []}]
    }
    found = ok(admin.post("/api/wiki/ask", json={"question": "작년 캠프에서 김하나가 좋아한 게임은?"}))
    assert found["answer"] == "보물찾기의 반응이 가장 좋았습니다"
    assert found["pages"] == [{"id": game["id"], "kind": "idea", "title": "캠프 보물찾기"}]
    assert "성탄" not in model(world).sent and "하나" not in model(world).requests[0].content

    model(world).answer = lambda given: {"sentences": []}
    assert ok(admin.post("/api/wiki/ask", json={"question": "캠프 버스 회사는?"}))["answer"] == "찾지 못했습니다"
    sent = len(model(world).requests)
    assert ok(admin.post("/api/wiki/ask", json={"question": "주차장 위치"})) == {"answer": "찾지 못했습니다", "sentences": [], "pages": [], "note": None}
    assert len(model(world).requests) == sent


def test_a_new_event_gets_lessons_as_tasks(world: World, admin: TestClient) -> None:
    model(world).answer = lambda given: {
        "sentences": [
            said("보물찾기의 반응이 좋았습니다", [2, 3]), said("저녁 예배가 길었습니다", [3], "아쉬웠던 점"),
            said("저녁 예배를 줄입니다", [4], "다음에 바꿀 점"), said("담요가 더 필요합니다", [4], "준비물과 업체"),
        ],
        "changes": [],
    }
    found = draft(admin, 1)
    settle_all(admin, found)
    [page_id] = ok(admin.post(f"/api/wiki/drafts/{found['id']}/save"))["pages"]
    assert ok(admin.get("/api/wiki/similar", params={"name": "가을 음악회"})) is None
    assert ok(admin.get("/api/wiki/similar", params={"name": "봄 캠프", "event_id": 1})) is None
    sent = len(model(world).requests)
    similar = ok(admin.get("/api/wiki/similar", params={"name": "2027 겨울캠프"}))
    assert [each["text"] for each in similar["lessons"]] == ["저녁 예배를 줄입니다", "저녁 예배가 길었습니다", "보물찾기의 반응이 좋았습니다"]
    assert similar["supplies"] == [{"text": "담요가 더 필요합니다", "page_id": page_id}] and len(model(world).requests) == sent
    task = {"page_id": page_id, "text": "담요가 더 필요합니다"}
    first, second = (ok(admin.post("/api/wiki/events/3/tasks", json=task)) for _ in range(2))
    assert (first["added"], second) == (True, {"added": False, "id": None})
    assert admin.post("/api/wiki/events/3/tasks", json={**task, "text": "지어낸 일"}).status_code == 409
    # 등록을 실행 취소하면 할 일이 없어지고, 다시 등록할 수 있다.
    ok(admin.delete(f"/api/event-tasks/{first['id']}"))
    assert ok(admin.post("/api/wiki/events/3/tasks", json=task))["added"] is True


def test_supplies_of_a_linked_page_become_tasks_too(world: World, admin: TestClient) -> None:
    """준비물은 행사 페이지와 이어진 준비물 페이지에서도 온다. 문장마다 자기 페이지의 번호를 함께 준다."""
    box = add_page(admin, "supply", "캠프 상자", ("목록", "손전등 열 개를 챙깁니다"))
    found = draft(admin, 1, by_hand=True)
    [page_id] = ok(admin.post(f"/api/wiki/drafts/{found['id']}/save"))["pages"]
    page = ok(admin.get(f"/api/wiki/pages/{page_id}"))
    ok(admin.put(f"/api/wiki/pages/{page_id}", json={"title": page["title"], "revision": 1, "sentences": [], "links": [box["id"]]}))
    similar = ok(admin.get("/api/wiki/similar", params={"name": "2027 겨울캠프"}))
    assert similar["supplies"] == [{"text": "손전등 열 개를 챙깁니다", "page_id": box["id"]}]
    assert ok(admin.post("/api/wiki/events/3/tasks", json=similar["supplies"][0]))["added"] is True


# 점검


def check(world: World, today: date, fake: FakeModel | None) -> list[Any]:
    with world.pool.connection() as conn:
        wiki_check.run(Desk(conn, fake, AiSettings("gemini" if fake else "off"), None), today)
        row = wiki_check.latest(conn)
    assert row is not None
    return [(each["kind"], [page["title"] for page in each["pages"]]) for each in row["findings"]]


def test_the_monthly_check_registers_a_todo(world: World, admin: TestClient) -> None:
    place = add_page(admin, "place", "가상 수련원", ("정보", "방이 열 개입니다"))
    add_page(admin, "idea", "보물찾기", ("내용", "가상 수련원에서 해 봤습니다"))
    add_page(admin, "lesson", "외딴 배움", ("내용", "일찍 준비합니다"))
    found = ok(admin.post("/api/wiki/events/1/draft", json={"by_hand": True}))
    [event] = ok(admin.post(f"/api/wiki/drafts/{found['id']}/save"))["pages"]
    with world.pool.connection() as conn:
        conn.execute("update wiki_revisions set saved_at = now() - interval '400 days' where page_id = %s", (place["id"],))
    RECORDS[1]["people"] = {"children": 43, "teachers": 9}
    today = date.today().replace(day=1)
    expected = [("alone", ["2026 가상 겨울캠프"]), ("changed", ["2026 가상 겨울캠프"]), ("alone", ["외딴 배움"]), ("old", ["가상 수련원"])]
    fake = FakeModel(lambda given: {"items": [{"pages": [1, 2], "reason": "인원이 다릅니다"}, {"pages": [1, 77], "reason": "없는 번호"}]})
    fake.fails = ModelError("잠시 후 다시")
    assert check(world, today, fake) == expected
    fake.fails = None
    # 실패한 날에는 다시 보내지 않고, 다음 날 한 번 더 시도한다.
    assert check(world, today, fake) == expected and len(fake.requests) == 1
    assert check(world, today + timedelta(days=1), fake)[-1][0] == "conflict"
    check(world, today + timedelta(days=2), fake)
    assert len(fake.requests) == 2
    assert [todo["title"] for todo in ok(admin.get("/api/todos"))] == ["위키 점검: 확인할 곳 5군데"]
    assert len(ok(admin.get("/api/wiki/check"))["findings"]) == 5

    page = ok(admin.get(f"/api/wiki/pages/{event}"))
    body = {"title": page["title"], "revision": page["revision"], "sentences": [], "links": [place["id"]], "refresh_facts": True}
    assert "아이 43명" in ok(admin.put(f"/api/wiki/pages/{event}", json=body))["body"]


def test_the_check_runs_without_ai(world: World, admin: TestClient) -> None:
    add_page(admin, "idea", "보물찾기")
    add_page(admin, "idea", "보물 찾기")
    kinds = [kind for kind, _ in check(world, date.today(), None)]
    assert kinds == ["alone", "alone", "double"]


def test_every_ai_task_can_be_compared(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    from demo.try_ai import TRIES, own_database, try_all

    assert {purpose for purpose, _, _ in TRIES} == set(TASKS) and len(sources_of(SAMPLES[0])) == 4
    fake = FakeModel(lambda given: {"sentences": [said("번호표로 70명이 줄을 섰습니다", [2])], "changes": []})
    with own_database(world.settings.database_url) as conn:
        [database] = conn.execute("select current_database() as name").fetchall()
        rows = try_all(Desk(conn, fake, AiSettings("gemini"), None), ["event_draft", "missing_view"])
    shown = capsys.readouterr().out
    assert "숫자가 기록과 다른 문장: 1건" in shown and "빠진 내용: 1건 ['문구']" in shown and "입력 1,000토큰, 출력 500토큰" in shown
    assert [row.split(" | ")[1:3] for row in rows][-2:] == [["가상 여름성경학교", "문제 5건"], ["AI 질문 제안", "실패"]]
    # 앱의 데이터베이스에는 기록하지 않고, 시험용 데이터베이스는 지운다.
    with world.pool.connection() as conn:
        assert conn.execute("select from ai_uses").rowcount == 0
        assert conn.execute("select from pg_database where datname = %s", (database["name"],)).rowcount == 0


def test_search_prefers_titles(world: World, admin: TestClient) -> None:
    add_page(admin, "lesson", "간식 나누기", ("내용", "캠프에서 배웠습니다"))
    add_page(admin, "place", "캠프 장소", ("정보", "숲이 있습니다"))
    assert [row["title"] for row in ok(admin.get("/api/wiki/search", params={"q": "캠프"}))] == ["캠프 장소", "간식 나누기"]
    assert [row["title"] for row in ok(admin.get("/api/wiki/search", params={"q": "캠프", "kind": "lesson"}))] == ["간식 나누기"]
    assert set(wiki.SECTIONS) == set(wiki.KINDS)


def test_reviews_written_in_the_app_become_wiki_materials(world: World) -> None:
    """행사 모듈과 이어지는 길. 한 선생님의 답 세 개는 근거 하나로 센다."""
    admin = world.client()
    turn_on(admin, "wiki", "events")
    event = ok(admin.post("/api/events", json={"name": "가상 소풍", "held_on": "2026-05-05"}))["id"]
    for name in ("one", "two"):
        ok(world.client(name, "teacher").put(f"/api/events/{event}/review", json={"good": f"{name} 보물찾기", "bad": "더움", "next": "물 준비"}))
    kinds = [each["kind"] for each in ok(admin.get(f"/api/wiki/events/{event}/materials"))["materials"]]
    assert kinds == ["record", "review", "review"]
