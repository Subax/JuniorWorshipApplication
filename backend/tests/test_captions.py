"""예배 자막: 원고, 확인할 곳, 상태, 권한, 외부 접수함, 주일 준비판."""

from dataclasses import replace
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
        ok(admin.put(f"/api/teachers/{client.get('/api/me').json()['id']}", json={"name": role, "my_password": PASSWORD, "admin": False, "roles": [role]}))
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


def swap_library(world: World, **titles: str) -> None:
    """보관함을 (고유번호, 제목)으로 바꾼다."""
    with world.pool.connection() as conn:
        row = conn.execute("select id from studios").fetchone()
        assert row is not None
        studio.report(conn, row["id"], "가상", None, None, [studio.Title(uuid, title, "찬양") for uuid, title in titles.items()])
        captions.link_songs(conn, datetime.now(KST).date())


def make_ready(client: TestClient, week: Any) -> Any:
    for step in ("confirm", "ready"):
        week = ok(client.post(f"/api/captions/{DAY}/{step}", json={"revision": week["revision"]}))
    return week


def test_a_song_keeps_its_link_when_only_the_id_changes(world: World, admin: TestClient) -> None:
    week = make_ready(admin, ready_week(world, admin))
    assert week["state"] == "ready" and week["ready"]["by"] == "admin 선생님" and week["ready"]["at"]
    swap_library(world, new1="가상의 아침", new2="반짝이는 걸음")
    week = ok(admin.get(f"/api/captions/{DAY}"))
    assert week["state"] == "ready" and [song["linked"]["uuid"] for song in week["songs"]] == ["new1", "new2"]
    assert (week["studio"]["library_songs"], week["studio"]["connected"], week["studio"]["seen_at"]) == (2, False, None)
    assert ok(admin.get("/api/captions"))["weeks"][0]["ready"]["by"] == "admin 선생님"

    # 같은 제목이 둘이면 사람이 고를 때까지 '확인 중'이다.
    swap_library(world, one="가상의 아침", two="가상의 아침", new2="반짝이는 걸음")
    week = ok(admin.get(f"/api/captions/{DAY}"))
    assert (week["state"], week["confirmed"], week["ready"], week["checks_left"]) == ("review", None, None, 1)
    assert week["songs"][0]["how"] == "missing"
    for step in ("send", "ready"):
        assert admin.post(f"/api/captions/{DAY}/{step}", json={"revision": week["revision"]}).status_code == 409
    assert admin.get(f"/api/captions/{DAY}/export").status_code == 409
    swap_library(world, one="가상의 아침", new2="반짝이는 걸음")
    assert ok(admin.get(f"/api/captions/{DAY}"))["state"] == "ready"


def test_a_new_check_takes_a_ready_week_back(world: World, admin: TestClient) -> None:
    make_ready(admin, ready_week(world, admin))
    ok(admin.put("/api/settings/captions", json={"style": {"long_chars": 10}}))
    week = ok(admin.get(f"/api/captions/{DAY}"))
    assert week["state"] == "review" and week["checks_left"] > 0
    assert check_all(admin, week)["state"] == "ready"


def test_a_date_that_is_not_a_sunday_is_checked(admin: TestClient) -> None:
    today = datetime.now(KST).date()
    sunday, monday = DAY, upcoming_sunday(today) + timedelta(days=1)
    week = ok(admin.post("/api/captions/manuscripts", data={"text": f"{sunday.month}월 {sunday.day}일 예배\n{SONGS}"}))
    assert week["held_on"] == sunday.isoformat() and [check["kind"] for check in week["checks"]] == ["empty", "song", "song"]
    week = ok(admin.post("/api/captions/manuscripts", data={"text": f"{monday.month}/{monday.day}\n{SONGS}"}))
    assert week["held_on"] == upcoming_sunday(today).isoformat()
    assert any(f"{monday.month}월 {monday.day}일" in check["reason"] for check in week["checks"])


def test_a_manuscript_for_the_wrong_week_can_be_withdrawn(world: World, admin: TestClient) -> None:
    week = ready_week(world, admin)
    lyrics = {"text": "가상의 가사", "lines": None}
    week = ok(admin.put(f"/api/captions/songs/{week['songs'][0]['id']}/lyrics", json=lyrics))
    week = ok(admin.put(f"/api/captions/slides/{week['slides'][2]['id']}", json={"body": "먼저 웃으며 인사해 봅시다."}))
    before = week

    def shape(week: Any) -> Any:
        songs = [(song["title"], song["how"], song["linked"], song["lyrics"]) for song in week["songs"]]
        return songs, [(slide["name"], slide["body"], slide["video"]) for slide in week["slides"]], week["title"], len(week["checks"])

    week = give(admin, "1. 다른 주의 노래")
    week = give(admin, "제목 : 다른 주\n본문 : 눅 1:1\n자료 1.\n다른 주의 글")
    sermon, songs = week["manuscripts"][:2]
    assert [song["title"] for song in week["songs"]] == ["다른 주의 노래"]
    for paper in (sermon, songs):
        found = ok(admin.delete(f"/api/captions/manuscripts/{paper['id']}"))
    assert shape(found["week"]) == shape(before) and found["week"]["revision"] > before["revision"]
    assert admin.delete(f"/api/captions/manuscripts/{songs['id']}").status_code == 404
    assert "다른 주" not in str(ok(admin.get(f"/api/captions/{DAY}")))


def test_registering_again_takes_the_wrong_one_back(world: World, admin: TestClient) -> None:
    """날짜나 종류를 고쳐 다시 등록하면, 잘못 들어간 주일은 등록하기 전으로 돌아간다."""
    week = ready_week(world, admin)
    assert week["reopened"] is False
    ok(admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}))
    wrong = give(admin, "1. 다음 주의 노래")
    assert wrong["reopened"] is True and wrong["confirmed"] is None
    paper, later = wrong["manuscripts"][0]["id"], (DAY + timedelta(days=7)).isoformat()

    # 새 글을 받지 못하면 앞의 것도 그대로 둔다.
    monday = (DAY + timedelta(days=1)).isoformat()
    again = {"text": "1. 다음 주의 노래", "kind": "songs", "instead_of": str(paper)}
    assert admin.post("/api/captions/manuscripts", data=again | {"held_on": monday}).status_code == 422
    assert [song["title"] for song in ok(admin.get(f"/api/captions/{DAY}"))["songs"]] == ["다음 주의 노래"]

    moved = ok(admin.post("/api/captions/manuscripts", data=again | {"held_on": later}))
    assert (moved["held_on"], moved["reopened"]) == (later, False)
    assert [song["title"] for song in moved["songs"]] == ["다음 주의 노래"]
    back = ok(admin.get(f"/api/captions/{DAY}"))
    assert [song["title"] for song in back["songs"]] == [song["title"] for song in week["songs"]]
    assert back["reopened"] is True and paper not in [each["id"] for each in back["manuscripts"]]
    assert admin.post("/api/captions/manuscripts", data=again | {"held_on": later}).status_code == 404

    # 종류만 틀렸을 때도 같은 주일에서 바로잡는다.
    [songs] = moved["manuscripts"]
    sermon = give(admin, "자료 1.\n가상의 글", held_on=later, kind="sermon", instead_of=str(songs["id"]))
    assert (sermon["songs"], len(sermon["slides"]), len(sermon["manuscripts"])) == ([], 1, 1)


def test_withdrawing_an_older_manuscript_keeps_the_newer_draft(world: World, admin: TestClient) -> None:
    first = give(admin, "1. 첫째 노래")["manuscripts"][0]
    second = give(admin, "1. 둘째 노래")["manuscripts"][0]
    third = give(admin, "1. 셋째 노래")["manuscripts"][0]
    week = ok(admin.delete(f"/api/captions/manuscripts/{second['id']}"))["week"]
    assert [song["title"] for song in week["songs"]] == ["셋째 노래"]
    week = ok(admin.delete(f"/api/captions/manuscripts/{third['id']}"))["week"]
    assert [song["title"] for song in week["songs"]] == ["첫째 노래"]
    # 마지막 원고까지 취소하면 원고를 받기 전으로 돌아간다.
    assert ok(admin.delete(f"/api/captions/manuscripts/{first['id']}")) == {"held_on": DAY.isoformat(), "week": None}
    assert admin.get(f"/api/captions/{DAY}").status_code == 404


def test_withdrawing_everything_after_a_confirmation_keeps_the_file_names(world: World, admin: TestClient) -> None:
    week = ready_week(world, admin)
    week = ok(admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}))
    for paper in week["manuscripts"]:
        week = ok(admin.delete(f"/api/captions/manuscripts/{paper['id']}"))["week"]
    assert (week["slides"], week["songs"], week["confirmed"], week["checks_left"]) == ([], [], None, 2)


def test_saving_over_someone_elses_change_is_refused(world: World, admin: TestClient) -> None:
    week = ready_week(world, admin)
    song, slide, seen = week["songs"][0], week["slides"][2], week["revision"]
    week = ok(admin.put(f"/api/captions/slides/{slide['id']}", json={"body": "먼저 웃어 봅시다.", "revision": seen}))
    assert admin.put(f"/api/captions/slides/{slide['id']}", json={"body": "다른 글", "revision": seen}).status_code == 409
    assert admin.put(f"/api/captions/songs/{song['id']}", json={"by_hand": True, "revision": seen}).status_code == 409
    assert admin.put(f"/api/captions/songs/{song['id']}/lyrics", json={"text": "가사", "revision": seen}).status_code == 409
    assert ok(admin.get(f"/api/captions/{DAY}"))["slides"][2]["body"] == "먼저 웃어 봅시다."
    ok(admin.put(f"/api/captions/songs/{song['id']}", json={"by_hand": True, "revision": week["revision"]}))


def test_the_link_address_opens_outside_the_church(world: World, admin: TestClient) -> None:
    assert ok(admin.post("/api/captions/links", json={"name": "최가상 목사"}))["url"] is None
    world.settings = replace(world.settings, public_url="https://album.church.test")
    made = ok(world.client().post("/api/captions/links", json={"name": "최가상 목사"}))
    assert made["url"] == f"https://album.church.test/#/manuscript/{made['token']}"
