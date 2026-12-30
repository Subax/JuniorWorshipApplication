"""방송실 도우미와 전용 MCP 도구. 실제 ProPresenter 대신 공식 문서의 모양을 흉내 낸 가짜 서버를 쓴다."""

import io
import json
import re
from collections.abc import Iterator
from datetime import datetime, time, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from app import api_studio, studio
from app.sources import KST
from connection import AGENT, Config, Failed, Server, load, save
from conftest import World
from helper import Helper
from mcp_server import TOOLS, Tools, answer, serve
from propresenter import ALLOWED, ProPresenter
from test_captions import DAY, SERMON, SONGS, check_all, give, ok

WEEKDAY = datetime.combine(DAY - timedelta(days=2), time(18), KST)


class FakeProPresenter:
    """보관함, 재생 목록, 글 파일 가져오기(Paragraph Break, 1개)."""

    def __init__(self) -> None:
        self.shows: dict[str, tuple[str, list[str]]] = {}
        self.playlists: dict[str, tuple[str, list[dict[str, Any]]]] = {}
        self.playing: str | None = None
        self.asked: list[str] = []
        self.refuse_playlists = False
        self.modern = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                size = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(size)) if size else None
                outer.asked.append(f"{self.command} {self.path}")
                status, found = outer.handle(self.command, unquote(self.path), body)
                data = b"" if found is None else json.dumps(found).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = _answer

            def log_message(self, *_: Any) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        Thread(target=self.http.serve_forever, daemon=True).start()

    def add(self, name: str, slides: list[str]) -> str:
        uuid = f"00000000-0000-4000-8000-{len(self.shows):012}"
        self.shows[uuid] = (name, slides)
        return uuid

    def import_files(self, folder: Path) -> None:
        for path in sorted(folder.glob("*.txt")):
            if path.stem not in {name for name, _ in self.shows.values()}:
                self.add(path.stem, [part.strip("\n") for part in re.split(r"\n\n+", path.read_text("utf-8").strip())])

    def handle(self, method: str, path: str, body: Any) -> tuple[int, Any]:
        def ref(uuid: str, name: str, index: int = 0) -> dict[str, Any]:
            return {"uuid": uuid, "name": name, "index": index}

        if method == "GET" and path == "/version":
            return 200, {"name": "가상 맥", "platform": "mac", "os_version": "0", "host_description": "ProPresenter 7.9 (가상)", "api_version": "v1"}
        if method == "GET" and path == "/v1/libraries":
            return 200, [{"id": ref("lib-1", "찬양")}]
        if method == "GET" and path == "/v1/library/lib-1":
            return 200, {"updateType": "all", "items": [ref(uuid, name, n) for n, (uuid, (name, _)) in enumerate(self.shows.items())]}
        if method == "GET" and (match := re.fullmatch("/v1/presentation/(.+)", path)) and match[1] in self.shows:
            name, slides = self.shows[match[1]]
            shown = [{"enabled": True, "notes": "", "text": text.replace("\n", "\r"), "label": ""} for text in slides]
            return 200, {"id": ref(match[1], name), "groups": [{"name": "", "slides": shown[:1]}, {"name": "", "slides": shown[1:]}]}
        if method == "GET" and path == "/v1/playlists":
            lists = [{"id": ref(uuid, name), "type": "playlist", "playlists": []} for uuid, (name, _) in self.playlists.items()]
            return 200, [{"id": ref("group", "2027년"), "type": "group", "playlists": lists}]
        if method == "GET" and path == ("/v1/playlist/active" if self.modern else "/v1/playlist/current"):
            current = ref(self.playing, self.playlists[self.playing][0]) if self.playing else None
            return 200, {"presentation": {"playlist": current}, "announcements": None} if self.modern else current
        if method == "POST" and path == "/v1/playlists" and not self.refuse_playlists:
            uuid = f"list-{len(self.playlists)}"
            self.playlists[uuid] = (body["name"], [])
            return 200, {"id": ref(uuid, body["name"]), "type": "playlist", "playlists": []}
        if (match := re.fullmatch("/v1/playlist/(.+)", path)) and match[1] in self.playlists:
            name, items = self.playlists[match[1]]
            if method == "GET":
                return 200, {"id": ref(match[1], name), "items": items}
            if method == "PUT" and all(item["type"] == "header" or item["id"]["uuid"] in self.shows for item in body):
                self.playlists[match[1]] = (name, body)
                return 204, None
        return 404, None


class TestServer:
    """업무 서버를 실제 네트워크 없이 부른다."""

    __test__ = False

    def __init__(self, client: TestClient, token: str) -> None:
        self.client, self.headers = client, {"Authorization": f"Bearer {token}"}

    def ask(self, method: str, path: str, body: Any = None) -> Any:
        response = self.client.request(method, f"/api/studio{path}", json=body, headers=self.headers)
        if response.is_error:
            raise Failed(str(response.json()["detail"]), response.status_code)
        return response.json()


@pytest.fixture
def booth() -> Iterator[FakeProPresenter]:
    fake = FakeProPresenter()
    yield fake
    fake.http.shutdown()
    fake.http.server_close()


@pytest.fixture
def admin(world: World, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(api_studio, "now", lambda: WEEKDAY)
    client = world.client()
    ok(client.put("/api/settings/modules", json={"on": ["captions"]}))
    return client


@pytest.fixture
def server(world: World, admin: TestClient) -> TestServer:
    code = ok(admin.post("/api/studio/devices", json={"name": "방송실 맥"}))["code"]
    client = world.visitor()
    return TestServer(client, ok(client.post("/api/studio/register", json={"code": code}))["token"])


@pytest.fixture
def helper(server: TestServer, booth: FakeProPresenter, tmp_path: Path) -> Helper:
    return Helper(server, ProPresenter(booth.url), tmp_path / "자막")  # type: ignore[arg-type]


@pytest.fixture
def tools(admin: TestClient, server: TestServer, booth: FakeProPresenter) -> Tools:
    """관리자가 방송실 AI 도구를 켠 상태."""
    allow_ai(admin, True)
    return Tools(server, ProPresenter(booth.url))  # type: ignore[arg-type]


def allow_ai(admin: TestClient, on: bool) -> None:
    ok(admin.put("/api/settings/studio_ai", json={"on": on}))


def confirm(admin: TestClient) -> Any:
    week = check_all(admin, ok(admin.get(f"/api/captions/{DAY}")))
    return ok(admin.post(f"/api/captions/{DAY}/confirm", json={"revision": week["revision"]}))


def sermon(number: int) -> str:
    """모양이 조금씩 다른 가상 원고."""
    return [
        "2026. 1. 4. (주일) 설교\n제목 : 가상 하나\n본문 : 눅 2:25\n\n자료 1.\n영상 / 전달 예정\n\n자료 2.\n오늘은 <기다림>을 배웁니다. / 검은 배경\n\n자료 3.\n(중략) 가상의 글 (눅 2:25)",
        "제목: 가상 둘\n본문: 마태복음 5장 3절\n자료 1. 첫 줄\n둘째 줄, \"따옴표\"와 & 기호\n자료 2.\n<여러 줄에\n걸친> 강조 (눅 2:28-30 _ 새번역",
        "카톡으로 보냅니다 🙂\n제목 : 가상 셋\n본문 : 시 1:1\n자료 1.\n이모지 🌱도 그대로\n자료 2.\n  앞뒤 공백이 있는 글  \n\n빈 줄 뒤의 글\n자료 3.\n사랑/소망",
        "제목 : 가상 넷\n본문 : 요일 1:1\n" + "\n".join(f"자료 {n}.\n{n}번째 장의 글입니다.\n두 번째 줄 {n}" for n in range(1, 13)),
    ][number]


@pytest.mark.parametrize("number", range(4))
def test_four_manuscripts_arrive_without_a_single_difference(
    number: int, admin: TestClient, helper: Helper, booth: FakeProPresenter, tmp_path: Path
) -> None:
    """통과 기준: 원고, 내보내기, ProPresenter 가져오기, 다시 읽기까지 글자 차이 0건."""
    booth.add("반짝이는 걸음", ["보관함의 가사"])
    helper.run_once()
    give(admin, SONGS)
    give(admin, sermon(number))
    songs = ok(admin.get(f"/api/captions/{DAY}"))["songs"]
    ok(admin.put(f"/api/captions/songs/{songs[0]['id']}/lyrics", json={"text": "가상의 아침이 오면\n함께 걸어요\n\n작은 손을 잡고"}))
    confirm(admin)
    assert "가져와 주세요" in helper.run_once()
    assert ok(admin.get(f"/api/captions/{DAY}"))["state"] == "review"

    booth.import_files(tmp_path / "자막")
    assert helper.run_once() == "방송 준비 완료"
    week = ok(admin.get(f"/api/captions/{DAY}"))
    assert week["state"] == "ready" and week["delivery"]["finished_at"]
    assert [(file["state"], file["differences"]) for file in week["delivery"]["result"]] == [("same", [])] * 2
    # 원고의 글자가 방송실까지 그대로 갔는지, 앱을 거치지 않고 직접 비교한다.
    shown = "".join(text for name, slides in booth.shows.values() if "말씀" in name for text in slides)
    letters = [letter for letter in shown if not letter.isspace()]
    expected = "".join(part["text"] for slide in week["slides"] for part in slide["parts"])
    assert letters == [letter for letter in expected if not letter.isspace()]

    [(name, items)] = booth.playlists.values()
    assert name.startswith(str(DAY)) and [item["id"]["name"] for item in items] == ["가상의 아침", "반짝이는 걸음", f"{DAY} 말씀"]
    assert helper.run_once() == "전달할 자막이 없습니다."


def test_a_wrong_letter_is_found(admin: TestClient, helper: Helper, booth: FakeProPresenter) -> None:
    give(admin, SERMON)
    confirm(admin)
    booth.add(f"{DAY} 말씀", ["오늘은 기다림을 함께 배웁니다. (눅 2:25)", "먼저 인사해 봅시다", "남는 장"])
    assert "글자가 다릅니다" in helper.run_once()
    week = ok(admin.get(f"/api/captions/{DAY}"))
    [file] = week["delivery"]["result"]
    assert week["state"] == "review" and (file["slides"], file["slides_found"]) == (2, 3)
    assert file["differences"] == [
        {"slide": 2, "expected": "먼저 인사해 봅시다.", "found": "먼저 인사해 봅시다"},
        {"slide": 3, "expected": None, "found": "남는 장"},
    ]
    assert booth.playlists == {}


def test_a_failed_playlist_is_left_to_people(admin: TestClient, helper: Helper, booth: FakeProPresenter, tmp_path: Path) -> None:
    give(admin, SERMON)
    confirm(admin)
    helper.run_once()
    booth.import_files(tmp_path / "자막")
    booth.refuse_playlists = True
    assert "직접 만들어" in helper.run_once()
    week = ok(admin.get(f"/api/captions/{DAY}"))
    assert week["state"] == "ready" and week["delivery"]["playlist_problem"]
    # 다시 보내면 처음부터 검사한다. 방송반이 고친 같은 이름의 목록은 그대로 둔다.
    booth.refuse_playlists = False
    name = f"{DAY} 주니어워십"
    booth.playlists["mine"] = (name, [{"id": {"uuid": "", "name": "방송반이 고친 순서", "index": 0}, "type": "header"}])
    ok(admin.post(f"/api/captions/{DAY}/send"))
    assert helper.run_once() == "방송 준비 완료"
    assert booth.playlists["mine"][1][0]["id"]["name"] == "방송반이 고친 순서"
    assert [found[0] for found in booth.playlists.values()] == [name, f"{name} (2)"]


def test_only_a_confirmed_draft_leaves_the_app(admin: TestClient, server: TestServer, helper: Helper, tmp_path: Path) -> None:
    give(admin, SERMON)
    allow_ai(admin, True)
    with pytest.raises(Failed, match="확인 완료"):
        server.ask("POST", "/send", {"held_on": str(DAY)})
    assert helper.run_once() == "전달할 자막이 없습니다." and not (tmp_path / "자막").exists()
    week = confirm(admin)
    # 확인한 뒤에 고치면 도우미가 들고 있던 일감도 거절된다.
    ok(admin.put(f"/api/captions/slides/{week['slides'][2]['id']}", json={"body": "먼저 인사해요."}))
    assert helper.run_once() == "전달할 자막이 없습니다."
    with pytest.raises(Failed, match="바뀌었습니다"):
        server.ask("POST", f"/work/{DAY}/{week['revision']}/found", {"presentations": []})


def test_the_helper_never_overwrites_a_file(admin: TestClient, helper: Helper, tmp_path: Path) -> None:
    give(admin, SERMON)
    confirm(admin)
    mine = tmp_path / "자막" / f"{DAY} 말씀.txt"
    mine.parent.mkdir()
    mine.write_text("방송반의 파일")
    assert "옮겨 주세요" in helper.run_once()
    assert mine.read_text() == "방송반의 파일"
    [device] = ok(admin.get("/api/studio/devices"))
    assert device["online"] and "옮겨 주세요" in device["problem"]


@pytest.mark.parametrize(
    ("hour", "minute", "paused"), [(8, 59, False), (9, 0, True), (11, 59, True), (12, 0, False)]
)
def test_no_delivery_during_the_service(hour: int, minute: int, paused: bool) -> None:
    sunday = datetime.combine(DAY, time(hour, minute), KST)
    assert (studio.pause_ends(sunday, time(11), 60) is not None) is paused
    assert studio.pause_ends(sunday - timedelta(days=1), time(11), 60) is None


def test_the_helper_rests_on_sunday_morning(
    admin: TestClient, helper: Helper, server: TestServer, booth: FakeProPresenter, monkeypatch: pytest.MonkeyPatch
) -> None:
    give(admin, SERMON)
    week = confirm(admin)
    monkeypatch.setattr(api_studio, "now", lambda: datetime.combine(DAY, time(9), KST))
    assert "예배 시간" in helper.run_once() and booth.asked == []
    with pytest.raises(Failed, match="예배 시간"):
        server.ask("POST", f"/work/{DAY}/{week['revision']}/found", {"presentations": []})
    # 예배가 끝난 뒤에도 지난 예배의 자막은 보내지 않는다.
    monkeypatch.setattr(api_studio, "now", lambda: datetime.combine(DAY, time(13), KST))
    assert helper.run_once() == "전달할 자막이 없습니다."


def test_registration(world: World, admin: TestClient) -> None:
    device = ok(admin.post("/api/studio/devices", json={"name": "방송실 맥"}))
    visitor = world.visitor()
    assert visitor.get("/api/studio/work").status_code == 401
    # 화면에는 번호가 넷씩 띄어 보이므로 그대로 옮겨 적어도 등록된다.
    shown = f" {device['code'][:4]} {device['code'][4:]} "
    token = ok(visitor.post("/api/studio/register", json={"code": shown}))["token"]
    assert visitor.post("/api/studio/register", json={"code": device["code"]}).status_code == 401
    headers = {"Authorization": f"Bearer {token}"}
    assert visitor.get("/api/studio/work", headers=headers).status_code == 200
    for path in ("/api/students", "/api/me", "/api/captions", "/api/studio/devices", "/api/tablet/students?grade=3"):
        assert visitor.get(path, headers=headers).status_code == 401
    again = ok(admin.post(f"/api/studio/devices/{device['id']}/code"))["code"]
    for guess in range(4):
        visitor.post("/api/studio/register", json={"code": f"{guess:08}"})
    assert visitor.post("/api/studio/register", json={"code": again}).status_code == 401
    ok(admin.delete(f"/api/studio/devices/{device['id']}"))
    assert visitor.get("/api/studio/work", headers=headers).status_code == 401


def test_only_reading_and_playlists_are_possible(booth: FakeProPresenter) -> None:
    booth.add("가상", ["글"])
    presenter = ProPresenter(booth.url)
    for method, path in (
        ("GET", "/v1/trigger/next"), ("GET", "/v1/presentation/x/trigger"), ("GET", "/v1/playlist/focused/0/trigger"),
        ("GET", "/v1/clear/layer/slide"), ("DELETE", "/v1/playlist/x"), ("DELETE", "/v1/presentation/x"), ("GET", "/v1/presentation/../trigger/next"),
    ):
        with pytest.raises(Failed, match="허용하지 않은"):
            presenter._ask(method, path)
    assert booth.asked == [] and {method for method, _ in ALLOWED} == {"GET", "POST", "PUT"}


@pytest.mark.parametrize("modern", [False, True])
def test_the_current_playlist_is_read_from_both_versions(booth: FakeProPresenter, modern: bool) -> None:
    booth.modern = modern
    presenter = ProPresenter(booth.url)
    assert presenter.current_playlist() is None
    presenter.make_playlist("가상 예배", [{"title": "가상 곡", "uuid": None}])
    booth.playing = "list-0"
    assert presenter.current_playlist() == {"name": "가상 예배", "items": ["가상 곡"]}


def test_a_closed_propresenter_is_reported(admin: TestClient, server: TestServer, tmp_path: Path) -> None:
    helper = Helper(server, ProPresenter("http://127.0.0.1:9"), tmp_path)  # type: ignore[arg-type]
    assert "연결하지 못했습니다" in helper.run_once()
    [device] = ok(admin.get("/api/studio/devices"))
    assert device["propresenter"] is None and device["problem"].startswith("ProPresenter")


def test_the_settings_file_is_private(tmp_path: Path) -> None:
    path = tmp_path / "studio.json"
    config = Config("https://app.test", "token", "http://127.0.0.1:1", "/자막")
    save(config, path)
    save(config, path)
    assert load(path) == config and path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(Failed, match="register"):
        load(tmp_path / "none")


# 전용 MCP 도구


def ask(tools: Tools, method: str, params: dict[str, Any] | None = None) -> Any:
    found = answer(tools, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    assert found is not None
    return found


def use(tools: Tools, name: str, **given: Any) -> tuple[bool, str]:
    result = ask(tools, "tools/call", {"name": name, "arguments": given})["result"]
    return not result["isError"], result["content"][0]["text"]


GIVEN: dict[str, dict[str, Any]] = {
    "list_captions": {},
    "read_order": {},
    "find_song": {"title": "반짝이는 걸음"},
    "make_draft": {"text": SONGS, "held_on": str(DAY)},
    "send_to_studio": {"held_on": str(DAY)},
    "check_delivery": {"held_on": str(DAY)},
}


def test_the_tools_are_off_until_an_admin_turns_them_on(
    world: World, admin: TestClient, server: TestServer, booth: FakeProPresenter
) -> None:
    """원고가 AI 회사로 전송될 수 있어 기본은 꺼짐이다. 방송실 맥만 읽는 도구도 마찬가지다."""
    tools = Tools(server, ProPresenter(booth.url))  # type: ignore[arg-type]
    booth.add("반짝이는 걸음", ["보관함의 가사"])
    assert ok(admin.get("/api/settings"))["values"]["studio_ai"] == {"on": False}

    def all_refused(reason: str) -> None:
        for name in tools._all():
            done, text = use(tools, name, **GIVEN[name])
            assert not done and reason in text, name

    assert set(GIVEN) == set(tools._all())
    all_refused("방송실 AI 도구가 꺼져 있습니다")
    assert booth.asked == [] and admin.get(f"/api/captions/{DAY}").status_code == 404
    # 도구를 거치지 않고 주소를 직접 불러도 같다. 자막 전달은 그대로 된다.
    for method, path in (("GET", "/songs?title=가"), ("POST", "/drafts"), ("POST", "/send"), ("GET", f"/result?held_on={DAY}")):
        with pytest.raises(Failed) as refusal:
            server.ask(method, path, {"text": SONGS, "held_on": str(DAY)} if method == "POST" else None)
        assert refusal.value.status == 403
    assert server.ask("GET", "/work")["delivery"] is None

    assert world.client("park", "teacher").put("/api/settings/studio_ai", json={"on": True}).status_code == 403
    allow_ai(admin, True)
    assert use(tools, "list_captions")[0] and use(tools, "find_song", title="반짝이는 걸음")[0]
    # 켠 뒤에도 매번 확인한다. 끄면 바로 멈추고, 앱에 연결되지 않으면 거절한다.
    allow_ai(admin, False)
    all_refused("방송실 AI 도구가 꺼져 있습니다")
    allow_ai(admin, True)
    studio_id = ok(admin.get("/api/studio/devices"))[0]["id"]
    ok(admin.delete(f"/api/studio/devices/{studio_id}"))
    all_refused("등록되지 않은 도우미")
    tools = Tools(Server("http://127.0.0.1:9", "token"), ProPresenter(booth.url))
    asked = len(booth.asked)
    assert not any(use(tools, name, **GIVEN[name])[0] for name in tools._all()) and len(booth.asked) == asked


def test_a_settings_bundle_never_turns_the_tools_on(admin: TestClient) -> None:
    allow_ai(admin, True)
    exported = ok(admin.get("/api/settings/export"))
    assert "studio_ai" not in exported["settings"]
    allow_ai(admin, False)
    exported["settings"]["studio_ai"] = {"on": True}
    ok(admin.post("/api/settings/import", json={"bundle": exported, "apply": True}))
    assert ok(admin.get("/api/settings"))["values"]["studio_ai"] == {"on": False}


def test_six_tools_and_none_of_them_moves_or_deletes(tools: Tools) -> None:
    listed = ask(tools, "tools/list")["result"]["tools"]
    names = ["list_captions", "read_order", "find_song", "make_draft", "send_to_studio", "check_delivery"]
    assert [tool["name"] for tool in listed] == names == list(tools._all())
    forbidden = re.compile("delete|remove|clear|trigger|next|previous|focus|confirm|삭제|넘기|확인 완료하기", re.IGNORECASE)
    assert not any(forbidden.search(tool["name"] + tool["title"]) for tool in TOOLS)
    for name in ("next_slide", "delete_playlist", "trigger", "confirm"):
        assert ask(tools, "tools/call", {"name": name, "arguments": {}})["error"]["code"] == -32602


def test_the_agent_prepares_but_a_person_confirms(
    admin: TestClient, tools: Tools, helper: Helper, booth: FakeProPresenter, tmp_path: Path
) -> None:
    booth.add("반짝이는 걸음", ["보관함의 가사"])
    helper.run_once()
    assert "반짝이는 걸음" in use(tools, "list_captions")[1] and use(tools, "read_order") == (True, "재생 중인 목록이 없습니다.")
    assert json.loads(use(tools, "find_song", title="가상의 아침")[1])["missing"] is True
    lyrics = [{"title": "가상의 아침", "text": "하나\n\n둘"}, {"title": "모르는 곡", "text": "셋"}]
    done, text = use(tools, "make_draft", text=SONGS, held_on=str(DAY), lyrics=lyrics)
    draft = json.loads(text)
    assert done and [song["how"] for song in draft["songs"]] == ["lyrics", "library"] and draft["unused_lyrics"] == ["모르는 곡"]
    assert use(tools, "make_draft", text=SERMON, kind="sermon", held_on=str(DAY))[0]

    done, reason = use(tools, "send_to_studio", held_on=str(DAY))
    assert not done and "확인 완료" in reason
    confirm(admin)
    assert use(tools, "send_to_studio", held_on=str(DAY))[0]
    helper.run_once()
    booth.import_files(tmp_path / "자막")
    helper.run_once()
    result = json.loads(use(tools, "check_delivery", held_on=str(DAY))[1])
    assert result["state"] == "ready" and all(file["differences"] == [] for file in result["delivery"]["result"])
    assert not use(tools, "check_delivery")[0] and not use(tools, "find_song", title="가", other="나")[0]


def test_both_protocol_versions(tools: Tools) -> None:
    meta = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}}
    found = ask(tools, "server/discover", meta)["result"]
    assert found["resultType"] == "complete" and "2026-07-28" in found["supportedVersions"] and found["capabilities"] == {"tools": {}}
    listed = ask(tools, "tools/list", meta)["result"]
    assert listed["resultType"] == "complete" and listed["ttlMs"] > 0
    old = ask(tools, "tools/list", {"_meta": {"io.modelcontextprotocol/protocolVersion": "1900-01-01"}})["error"]
    assert old["code"] == -32022 and old["data"]["requested"] == "1900-01-01"
    for wanted, given in (("2025-06-18", "2025-06-18"), ("1.0", "2025-11-25")):
        assert ask(tools, "initialize", {"protocolVersion": wanted, "capabilities": {}})["result"]["protocolVersion"] == given
    assert ask(tools, "resources/list")["error"]["code"] == -32601
    # 한 줄에 메시지 하나. 알림에는 답하지 않는다.
    lines = ['{"jsonrpc":"2.0","method":"notifications/initialized"}', "{broken", "[]", '{"jsonrpc":"2.0","id":7,"method":"ping"}']
    out = io.StringIO()
    serve(tools, io.StringIO("\n".join(lines) + "\n"), out)
    answers = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [each.get("error", {}).get("code") for each in answers] == [-32700, -32600, None] and answers[-1]["id"] == 7


@pytest.mark.parametrize(("url", "allowed"), [
    ("https://app.church.test", True), ("http://127.0.0.1:8000", True), ("http://mini.local:8000", True), ("http://192.168.0.5:8000", True),
    ("http://app.church.test", False), ("app.church.test", False), ("file:///etc/hosts", False), ("http://8.8.8.8", False),
])
def test_the_token_never_travels_without_https(url: str, allowed: bool) -> None:
    if allowed:
        Server(url, "token")
    else:
        with pytest.raises(Failed, match="https"):
            Server(url, "token")


def test_the_token_does_not_follow_to_another_address() -> None:
    asked: list[str] = []
    agents: list[str] = []

    class Elsewhere(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            agents.append(self.headers["User-Agent"])
            self.send_response(302)
            self.send_header("Location", "/stolen")
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
    Thread(target=http.serve_forever, daemon=True).start()
    with pytest.raises(Failed):
        Server(f"http://127.0.0.1:{http.server_port}", "token").ask("GET", "/work")
    http.shutdown()
    http.server_close()
    assert asked == ["/api/studio/work"]
    # Cloudflare는 파이썬의 기본 이름을 로봇으로 보고 막는다.
    assert agents == [AGENT] and "urllib" not in AGENT
