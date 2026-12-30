"""예배 자막: 원고, 확인할 곳, 상태, 권한, 외부 접수함, 주일 준비판."""

from datetime import date, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import captions, studio, sunday
from app.folders import upcoming_sunday
from app.preferences import current
from app.sources import KST
from conftest import PASSWORD, World, enroll

DAY = upcoming_sunday(datetime.now(KST).date()) + timedelta(weeks=1)
SONGS = "안녕하세요, 송리스트입니다!\n\n1. 가상의 아침\n2. 반짝이는 걸음 - AR"
SERMON = """제목 : 가상의 말씀
본문 : 눅 2:25

자료 1.
영상 / 전달 예정

자료 2.
오늘은 <기다림>을 함께 배웁니다. (눅 2:25)

자료 3.
먼저 인사해 봅시다."""


def ok(response: Any) -> Any:
    assert response.is_success, response.text
    return response.json()


@pytest.fixture
def admin(world: World) -> TestClient:
    client = world.client()
    ok(client.put("/api/settings/modules", json={"on": ["captions"]}))
    return client


def give(client: TestClient, text: str, **more: str) -> Any:
    return ok(client.post("/api/captions/manuscripts", data={"text": text, "held_on": DAY.isoformat(), **more}))


def fill_library(world: World, *titles: str) -> None:
    with world.pool.connection() as conn:
        row = conn.execute("select id from studios").fetchone()
        studio_id = row["id"] if row else studio.add(conn, "방송실")
        studio.report(conn, studio_id, "가상", None, None, [studio.Title(f"id-{title}", title, "찬양") for title in titles])
        captions.link_songs(conn, datetime.now(KST).date())


def check_all(client: TestClient, week: Any) -> Any:
    for check in week["checks"]:
        if not check["done"]:
            week = ok(client.put(f"/api/captions/{DAY}/checks/{check['key']}"))
    return week


def ready_week(world: World, client: TestClient) -> Any:
    fill_library(world, "가상의 아침", "반짝이는 걸음")
    give(client, SONGS)
    return check_all(client, give(client, SERMON))


def test_the_module_starts_off(world: World) -> None:
    client = world.client()
    assert client.get("/api/captions").status_code == 403
    assert client.get("/api/sunday").status_code == 403


def test_from_draft_to_ready_and_back(world: World, admin: TestClient) -> None:
    fill_library(world, "가상의 아침", "반짝이는 걸음")
    give(admin, SONGS)
    week = give(admin, SERMON)
    assert (week["state"], week["title"], week["notes"]) == ("draft", "가상의 말씀", ["안녕하세요, 송리스트입니다!"])
    assert [song["how"] for song in week["songs"]] == ["library", "library"]
    assert [check["kind"] for check in week["checks"]] == ["video", "bible"]
    assert week["slides"][1]["parts"][1] == {"text": "기다림", "red": True}

    refused = admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]})
    assert refused.status_code == 409 and "2군데" in refused.json()["detail"]
    week = check_all(admin, week)
    assert week["state"] == "review" and week["checks_left"] == 0
    week = ok(admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}))
    assert week["state"] == "review" and week["confirmed"]
    week = ok(admin.post(f"/api/captions/{DAY}/ready", json={"revision": week["revision"]}))
    assert week["state"] == "ready"

    slide = week["slides"][2]
    week = ok(admin.put(f"/api/captions/slides/{slide['id']}", json={"body": "먼저 반갑게 인사해 봅시다."}))
    assert week["state"] == "review" and week["confirmed"] is None
    left = [check for check in week["checks"] if not check["done"]]
    assert [(check["kind"], check["slide_id"]) for check in left] == [("added", slide["id"])] and "반갑게" in left[0]["reason"]
    assert admin.get(f"/api/captions/{DAY}/export").status_code == 409


def test_someone_elses_change_is_not_confirmed_unseen(world: World, admin: TestClient) -> None:
    week = ready_week(world, admin)
    slide = week["slides"][2]
    ok(admin.put(f"/api/captions/slides/{slide['id']}", json={"body": slide["body"], "note": "크게"}))
    assert admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}).status_code == 409


def test_a_new_manuscript_keeps_what_did_not_change(world: World, admin: TestClient) -> None:
    week = ready_week(world, admin)
    ok(admin.put(f"/api/captions/slides/{week['slides'][2]['id']}", json={"body": "먼저 웃으며 인사해 봅시다."}))
    week = check_all(admin, ok(admin.get(f"/api/captions/{DAY}")))
    ok(admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}))

    week = give(admin, SERMON.replace("오늘은", "오늘 우리는"))
    assert week["state"] == "review" and not week["confirmed"] and len(week["manuscripts"]) == 3
    assert week["slides"][2]["body"] == "먼저 웃으며 인사해 봅시다."
    assert [check["kind"] for check in week["checks"] if not check["done"]] == ["bible"]

    week = give(admin, SERMON.replace("먼저 인사해", "크게 인사해"))
    assert week["slides"][2]["body"] == "크게 인사해 봅시다."
    assert any("고쳤던 글: 먼저 웃으며" in check["reason"] for check in week["checks"])


def test_a_message_without_content_does_not_erase_the_draft(admin: TestClient) -> None:
    give(admin, SERMON)
    week = give(admin, "수정본 곧 드리겠습니다", kind="sermon")
    assert len(week["slides"]) == 3 and week["title"] == "가상의 말씀"
    assert any("수정본 곧 드리겠습니다" in check["reason"] for check in week["checks"])


def test_songs_are_chosen_by_a_person_when_unclear(world: World, admin: TestClient) -> None:
    fill_library(world, "반짝이는걸음", "반짝이는 걸음 (느린 판)", "가상의 저녁")
    morning, steps = give(admin, SONGS)["songs"]
    assert (morning["how"], steps["how"]) == ("missing", "missing")
    assert [item["title"] for item in steps["candidates"]] == ["반짝이는걸음", "반짝이는 걸음 (느린 판)"]
    song = next(check for check in ok(admin.get(f"/api/captions/{DAY}"))["checks"] if check["kind"] == "song")
    assert admin.put(f"/api/captions/{DAY}/checks/{song['key']}").status_code == 409

    ok(admin.put(f"/api/captions/songs/{steps['id']}", json={"uuid": "id-반짝이는걸음"}))
    assert admin.put(f"/api/captions/songs/{steps['id']}", json={"uuid": "none"}).status_code == 409
    week = ok(admin.put(f"/api/captions/songs/{morning['id']}/lyrics", json={"text": "하나\n둘\n셋\n\n넷", "lines": 2}))
    assert [song["how"] for song in week["songs"]] == ["lyrics", "library"]
    assert week["songs"][0]["slides"] == ["하나\n둘", "셋", "넷"]
    # 연결한 곡이 보관함에서 사라지면 다시 알린다.
    fill_library(world, "가상의 저녁")
    assert [song["how"] for song in ok(admin.get(f"/api/captions/{DAY}"))["songs"]] == ["lyrics", "missing"]


def test_checks_for_long_text_marks_and_labels(admin: TestClient) -> None:
    give(admin, SERMON)
    ok(admin.put("/api/settings/captions", json={"style": {"long_chars": 20, "font": "가상체", "template": "말씀"}}))
    week = give(admin, "제목 : 가\n본문 : 없는책 3:1\n자료 1.\n" + "긴 글 " * 10 + "\n자료 2.\n짝이 <없는 글\n자료 3.\nChorus 1\n자료 4.\n글 (없는책 3:1)")
    kinds = [check["kind"] for check in week["checks"] if check["where"].startswith("자료")]
    assert kinds == ["long", "mark", "label", "bible"] and week["font"] == "가상체"
    slide = week["slides"][0]
    week = ok(admin.put(f"/api/captions/slides/{slide['id']}", json={"body": "긴 글 긴 글\n\n긴 글 긴 글"}))
    assert "long" not in [check["kind"] for check in week["checks"]]


def test_export_lists_what_a_text_file_cannot_hold(world: World, admin: TestClient) -> None:
    week = ready_week(world, admin)
    ok(admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}))
    found = ok(admin.get(f"/api/captions/{DAY}/export"))
    [file] = found["files"]
    assert file == {
        "name": f"{DAY} 말씀.txt", "slides": 2, "text": "오늘은 기다림을 함께 배웁니다. (눅 2:25)\n\n먼저 인사해 봅시다.\n",
    }
    assert found["import_settings"] == {"delimiter": "Paragraph Break", "per_slide": 1, "template": None}
    assert found["red"]["slides"] == [{"name": "자료 2", "words": ["기다림"]}] and found["videos"] == ["자료 1"]
    download = admin.get(f"/api/captions/{DAY}/files/0.txt")
    assert download.content.decode() == file["text"] and "attachment" in download.headers["content-disposition"]
    assert admin.get(f"/api/captions/{DAY}/files/1.txt").status_code == 404
    refused = admin.post(f"/api/captions/{DAY}/send")
    assert refused.status_code == 409 and "글 파일" in refused.json()["detail"]

    # 고친 뒤에는 새 이름을 써서 방송실의 이전 파일을 덮어쓰지 않는다.
    ok(admin.put(f"/api/captions/slides/{week['slides'][2]['id']}", json={"body": "먼저 인사해요."}))
    week = check_all(admin, ok(admin.get(f"/api/captions/{DAY}")))
    ok(admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}))
    assert ok(admin.get(f"/api/captions/{DAY}/export"))["files"][0]["name"] == f"{DAY} 말씀 2판.txt"


def test_roles(world: World, admin: TestClient) -> None:
    give(admin, SERMON)
    slide = ok(admin.get(f"/api/captions/{DAY}"))["slides"][2]
    for role, edits in (("pastor", True), ("broadcast", True), ("homeroom", False), ("events", False)):
        client = world.client(role, "teacher")
        assert client.get("/api/captions").status_code == 403
        ok(admin.put(f"/api/teachers/{client.get('/api/me').json()['id']}", json={"name": role, "admin": False, "roles": [role]}))
        assert ok(client.get(f"/api/captions/{DAY}"))["can_edit"] is edits and client.get("/api/sunday").status_code == 200
        changed = client.put(f"/api/captions/slides/{slide['id']}", json={"body": slide["body"]})
        posted = client.post("/api/captions/manuscripts", data={"text": SONGS, "held_on": DAY.isoformat()})
        assert (changed.status_code, posted.status_code) == ((200, 201) if edits else (403, 403))
        assert client.get("/api/studio/devices").status_code == 403
    assert world.client("tablet", "tablet").get("/api/captions").status_code == 403


def test_bad_manuscripts(world: World, admin: TestClient) -> None:
    def post(**given: Any) -> int:
        return admin.post("/api/captions/manuscripts", **given).status_code

    assert post(data={"text": " "}) == 422
    assert post(data={"text": "종류를 알 수 없는 글"}) == 422
    assert post(data={"text": SONGS, "held_on": (DAY + timedelta(days=1)).isoformat()}) == 422
    assert post(files={"file": ("a.txt", b"\x89PNG\x00\xff\xfe")}) == 422
    assert post(files={"file": ("a.txt", SONGS.encode("cp949"))}, data={"held_on": DAY.isoformat()}) == 201
    enroll(admin, "김하늘", 3, 0)
    assert post(data={"text": "1. 김하늘의 노래"}) == 422
    assert "하늘을" in give(admin, "1. 하늘을 보며")["warning"]


def test_the_pastors_link_only_drops_text_into_the_inbox(world: World, admin: TestClient) -> None:
    enroll(admin, "김하늘", 3, 0)
    token = ok(admin.post("/api/captions/links", json={"name": "최가상 목사"}))["token"]
    outside = world.guardian()
    assert outside.post("/api/manuscript/wrong", data={"text": SERMON}).status_code == 404
    text = SERMON.replace("먼저 인사해", "김하늘에게 인사해")
    assert ok(outside.post(f"/api/manuscript/{token}", data={"text": text, "held_on": DAY.isoformat()})) == {"ok": True}
    assert ok(outside.post(f"/api/manuscript/{token}", files={"file": ("a.txt", b"\xef\xbb\xbf" + SONGS.encode())})) == {"ok": True}
    assert outside.post(f"/api/manuscript/{token}", data={"text": ""}).status_code == 422
    assert outside.post(f"/api/manuscript/{token}", data={"text": "가" * 200_000}).status_code == 413
    for path in ("/api/captions", f"/api/captions/{DAY}", "/api/sunday", "/api/studio/work", "/api/captions/links"):
        assert outside.get(path).status_code == 404
    with world.album_pool.connection() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("select text from manuscript_inbox")

    week = ok(admin.get(f"/api/captions/{DAY}"))
    assert week["manuscripts"][0]["sender"] == "최가상 목사" and week["state"] == "draft"
    assert "김하늘" not in str(week) and "name" in [check["kind"] for check in week["checks"]]
    with world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from manuscript_inbox").fetchone() == {"n": 0}

    [link] = ok(admin.get("/api/captions/links"))
    assert "token" not in link
    ok(admin.delete(f"/api/captions/links/{link['id']}"))
    assert outside.post(f"/api/manuscript/{token}", data={"text": SERMON}).status_code == 404


def test_the_link_is_closed_while_the_module_is_off(world: World, admin: TestClient) -> None:
    token = ok(admin.post("/api/captions/links", json={"name": "최가상 목사"}))["token"]
    ok(admin.put("/api/settings/modules", json={"on": []}))
    assert world.guardian().post(f"/api/manuscript/{token}", data={"text": SERMON}).status_code == 403


def test_the_sunday_board_and_the_saturday_todo(world: World, admin: TestClient) -> None:
    board = ok(admin.get("/api/sunday"))
    assert [item["kind"] for item in board["items"]] == ["captions", "songs", "order", "tablets"]
    assert board["next"]["title"] == "원고 등록" and not board["ready"]
    assert "sound" not in str(board)

    saturday = datetime.combine(DAY - timedelta(days=1), datetime.min.time(), KST).replace(hour=18)

    def remind(now: datetime) -> list[str]:
        with world.pool.connection() as conn:
            sunday.remind(conn, current(conn, world.settings.church), now)
        return [todo["title"] for todo in admin.get("/api/todos").json()]

    assert remind(saturday - timedelta(days=1)) == []
    assert remind(saturday) == ["주일 준비: 원고 등록"]
    week = ready_week(world, admin)
    ok(admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}))
    assert remind(saturday) == ["주일 준비: 방송실 자막 확인"]
    ok(admin.post(f"/api/captions/{DAY}/ready", json={"revision": week["revision"]}))
    with world.pool.connection() as conn:
        assert sunday.board(conn, world.settings.church, saturday)["ready"]
    assert remind(saturday) == []


def test_the_board_names_quiet_tablets_and_swaps(world: World, admin: TestClient) -> None:
    code = ok(admin.post("/api/devices", json={"name": "1층 입구"}))["code"]
    items = {item["kind"]: item for item in ok(admin.get("/api/sunday"))["items"]}
    assert not items["tablets"]["ready"] and "1층 입구" in items["tablets"]["detail"] and items["order"]["ready"]
    tablet = world.visitor()
    ok(tablet.post("/api/devices/register", json={"code": code}))
    tablet.get("/api/me")
    held_on = ok(admin.get("/api/sunday"))["held_on"]
    ok(admin.post(f"/api/duties/{held_on}/prayer/swap", json={"wanted": True}))
    items = {item["kind"]: item for item in ok(admin.get("/api/sunday"))["items"]}
    assert items["tablets"]["ready"] and not items["order"]["ready"] and "기도" in items["order"]["detail"]
    assert PASSWORD not in str(items) and isinstance(date.fromisoformat(held_on), date)
