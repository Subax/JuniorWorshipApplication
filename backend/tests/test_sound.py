"""음향 도우미: 사람이 승인한 작은 조절만 콘솔에 닿고, 의심스러우면 멈춘다."""

import re
import socket
import struct
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from threading import Thread
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

import connection
import console as console_file
import sound as helper_file
from app import api_sound, api_studio, sound, sunday
from app.preferences import current
from app.sources import KST
from connection import Config, Failed
from conftest import PASSWORD, World
from console import ALLOWED, MixingStation, decode, encode
from sound import SoundHelper
from test_captions import ok
from test_studio import TestServer

START = datetime(2027, 1, 3, 10, 30, tzinfo=KST)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def tick(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class FakeConsole:
    """메모리 안의 콘솔. 채널 볼륨과 소리 크기만 있다."""

    name, checked = "가상 콘솔", True

    def __init__(self) -> None:
        self.volume = {1: -10.0, 2: -5.0}
        self.level: dict[int, float] = {1: -30.0, 2: -20.0}
        self.offline = False
        self.sent: list[tuple[int, float]] = []
        self.after_set: Callable[[], None] = lambda: None

    def faders(self, numbers: list[int]) -> dict[int, float]:
        if self.offline:
            raise Failed("콘솔 연결 끊김")
        return {number: self.volume[number] for number in numbers}

    def levels(self, numbers: list[int]) -> dict[int, float]:
        return {number: self.level[number] for number in numbers}

    def set_fader(self, number: int, db: float) -> None:
        self.sent.append((number, db))
        self.volume[number] = db
        self.after_set()


class Booth:
    """업무 화면, 방송실 도우미, 가짜 콘솔을 한 번에 다룬다."""

    def __init__(self, world: World, clock: Clock) -> None:
        self.world, self.clock, self.console = world, clock, FakeConsole()
        self.crew = world.client()
        ok(self.crew.put("/api/settings/modules", json={"on": ["sound"]}))
        code = ok(self.crew.post("/api/studio/devices", json={"name": "방송실 맥"}))["code"]
        visitor = world.visitor()
        self.server = TestServer(visitor, ok(visitor.post("/api/studio/register", json={"code": code}))["token"])
        self.helper = self.new_helper()
        self.channels = [
            ok(self.crew.post("/api/sound/channels", json={"number": number, "name": name, "target_db": -24}))["id"]
            for number, name in ((1, "설교 마이크"), (2, "사회 마이크"))
        ]

    def new_helper(self) -> SoundHelper:
        return SoundHelper(self.server, self.console, lambda: self.clock.now.timestamp(), self.clock.tick)  # type: ignore[arg-type]

    def beat(self, times: int = 1) -> str:
        message = ""
        for _ in range(times):
            self.clock.tick(1)
            message = self.helper.run_once()
        return message

    def ready(self) -> "Booth":
        """백업, 연결, 예배 시작까지 마친 상태."""
        ok(self.crew.post("/api/sound/backups", json={"made_on": "2027-01-02", "kept_at": "가상 USB"}))
        self.beat(2)
        ok(self.crew.post("/api/sound/service"))
        self.beat()
        return self

    def look(self) -> Any:
        return ok(self.crew.get("/api/sound"))

    def channel(self, number: int = 1) -> Any:
        return next(each for each in self.look()["channels"] if each["number"] == number)

    def approve(self, change: float, number: int = 1) -> Any:
        return self.crew.post("/api/sound/moves", json={"channel_id": self.channels[number - 1], "change_db": change})

    def states(self) -> list[str]:
        return [move["state"] for move in self.look()["moves"]][::-1]


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    for module in (api_sound, api_studio):
        monkeypatch.setattr(module, "now", lambda: clock.now)
    monkeypatch.setattr(api_sound, "today", lambda: clock.now.date())
    return clock


@pytest.fixture
def booth(world: World, clock: Clock) -> Booth:
    return Booth(world, clock)


def test_a_suggestion_is_applied_only_after_approval(booth: Booth) -> None:
    booth.ready()
    found = booth.channel()
    assert (found["change_db"], found["note"]) == (1.0, "목표보다 6.0dB 작음")
    assert booth.channel(2)["change_db"] == -1.0
    booth.beat(5)
    assert booth.console.sent == []
    ok(booth.approve(1.0))
    assert "조절했습니다" in booth.beat()
    booth.beat()
    assert booth.console.sent == [(1, -9.0)] and booth.states() == ["applied"]
    assert booth.channel()["fader_db"] == -9.0 and booth.channel()["stopped_at"] is None


def test_no_backup_no_change(booth: Booth) -> None:
    booth.beat(2)
    ok(booth.crew.post("/api/sound/service"))
    booth.beat()
    assert booth.channel()["change_db"] == 1.0
    refused = booth.approve(1.0)
    assert refused.status_code == 409 and "백업 기록" in refused.json()["detail"]
    backup = ok(booth.crew.post("/api/sound/backups", json={"made_on": "2027-01-03", "kept_at": "가상 USB"}))["id"]
    assert booth.crew.post(f"/api/sound/backups/{backup}/restored", json={"restored_on": "2027-01-01"}).status_code == 422
    ok(booth.crew.post(f"/api/sound/backups/{backup}/restored", json={"restored_on": "2027-01-03"}))
    assert booth.look()["backup"]["restored_on"] == "2027-01-03"
    ok(booth.approve(1.0))


def test_one_step_is_one_decibel(booth: Booth) -> None:
    booth.ready()
    for change in (1.5, 6, -3, 100):
        refused = booth.approve(change)
        assert refused.status_code == 409 and "한 번에 1dB" in refused.json()["detail"]
    for change in (0.5, -1.0, 0):
        assert "제안이 바뀌었습니다" in booth.approve(change).json()["detail"]
    with booth.world.pool.connection() as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            """insert into sound_moves (held_on, number, from_db, to_db, approved_by, approved_at)
               select held_on, 1, -10, -8, started_by, now() from sound_services"""
        )
    booth.beat(3)
    assert booth.console.sent == []


@pytest.mark.parametrize(("number", "sign"), [(1, 1), (2, -1)])
def test_a_whole_service_stays_within_three_decibels(booth: Booth, number: int, sign: int) -> None:
    booth.ready()
    booth.console.level = {1: -34.0, 2: 0.0}  # 목표와 멀어 계속 제안한다.
    start = booth.console.volume[number]
    booth.beat()
    for _ in range(3):
        ok(booth.approve(float(sign), number))
        booth.beat(2)
    found = booth.channel(number)
    assert found["change_db"] is None and "3dB를 모두 사용" in found["note"]
    assert booth.approve(float(sign), number).status_code == 409
    # 정지한 뒤 다시 시작해도 처음 볼륨이 기준이다.
    ok(booth.crew.delete("/api/sound/service"))
    booth.beat()
    ok(booth.crew.post("/api/sound/service"))
    booth.beat(2)
    assert booth.approve(float(sign), number).status_code == 409
    assert booth.console.volume[number] == start + 3 * sign and len(booth.console.sent) == 3


def test_a_touched_channel_stops_at_once(booth: Booth) -> None:
    booth.ready()
    ok(booth.approve(1.0))
    booth.console.volume[1] = -12.0  # 승인한 직후 사람이 만졌다.
    booth.beat(2)
    assert booth.console.sent == [] and booth.states() == ["expired"]
    assert "콘솔에서 직접 조절" in booth.channel()["note"] and booth.approve(1.0).status_code == 409
    # 다른 채널은 계속 사용한다. 만진 채널은 다시 시작해도 그날은 조절하지 않는다.
    ok(booth.approve(-1.0, 2))
    booth.beat(2)
    ok(booth.crew.post("/api/sound/service"))
    booth.beat(2)
    assert booth.channel()["change_db"] is None and booth.console.sent == [(2, -6.0)]


def test_a_touch_between_reading_and_setting_is_also_found(booth: Booth) -> None:
    booth.ready()
    ok(booth.approve(1.0))
    read, times = booth.console.faders, 0

    def touched_after_the_first_read(numbers: list[int]) -> dict[int, float]:
        nonlocal times
        times += 1
        if times == 2:
            booth.console.volume[1] = -12.0
        return read(numbers)

    booth.console.faders = touched_after_the_first_read  # type: ignore[method-assign]
    assert booth.beat() == "콘솔에서 직접 조절"
    booth.beat()
    assert booth.console.sent == [] and booth.states() == ["refused"] and booth.channel()["stopped_at"]


def test_soundcheck_before_the_service_does_not_stop_anything(booth: Booth) -> None:
    booth.beat(2)
    booth.console.volume[1] = -14.0
    booth.beat()
    assert booth.ready().channel()["change_db"] == 1.0


def test_nothing_waits_for_a_broken_connection(booth: Booth) -> None:
    booth.ready()
    ok(booth.approve(1.0))
    booth.console.offline = True
    booth.beat()
    assert booth.states() == ["expired"] and not booth.look()["console"]["connected"]
    assert "콘솔 연결 없음" in booth.approve(-1.0, 2).json()["detail"]
    booth.console.offline = False
    booth.beat(5)
    assert booth.console.sent == [] and booth.channel()["change_db"] == 1.0
    # 도우미가 조용해진 뒤 돌아와도 그 사이의 승인은 실행하지 않는다.
    ok(booth.approve(1.0))
    booth.clock.tick(11)
    assert booth.approve(-1.0, 2).status_code == 409
    booth.beat(3)
    assert booth.console.sent == [] and booth.states() == ["expired", "expired"]
    # 끊긴 사이에 손으로 바꾼 채널은 조절하지 않는다.
    booth.console.offline = True
    booth.beat()
    booth.console.offline, booth.console.volume[1] = False, -11.0
    booth.beat()
    assert booth.channel()["stopped_at"]


def test_an_approval_expires_without_the_helper(booth: Booth) -> None:
    """도우미가 조용해져도 화면의 승인은 시간이 지나면 만료로 보인다."""
    booth.ready()
    ok(booth.approve(1.0))
    assert booth.states() == ["approved"] and booth.channel()["moving"]
    booth.clock.tick(11)
    assert booth.states() == ["expired"] and not booth.channel()["moving"]
    booth.beat(2)
    assert booth.console.sent == [] and booth.states() == ["expired"]


def test_an_answer_that_never_came_back_is_not_repeated(booth: Booth) -> None:
    booth.ready()
    ok(booth.approve(1.0))
    booth.beat()
    booth.helper = booth.new_helper()  # 결과를 알리기 전에 도우미가 꺼졌다.
    booth.beat(3)
    assert booth.states() == ["unknown"] and "알 수 없음" in booth.channel()["note"] and len(booth.console.sent) == 1


def test_a_late_answer_is_dropped_by_the_helper(booth: Booth) -> None:
    booth.ready()
    ok(booth.approve(1.0))
    ask = booth.server.ask

    def slow(method: str, path: str, body: Any = None) -> Any:
        answer = ask(method, path, body)
        booth.clock.tick(5)
        return answer

    booth.server.ask = slow  # type: ignore[method-assign]
    assert "늦게 도착" in booth.beat() and booth.console.sent == []


def test_a_strange_result_stops_the_channel(booth: Booth) -> None:
    booth.ready()
    ok(booth.approve(1.0))
    booth.console.after_set = lambda: booth.console.volume.update({1: 0.0})
    assert "승인한 값과 다름" in booth.beat()
    booth.beat()
    assert booth.states() == ["refused"] and booth.channel()["stopped_at"]


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"to_db": -7.0}, "1dB"), ({"to_db": float("nan")}, "1dB"), ({"from_db": -6.0, "to_db": -6.5}, "3dB"),
        ({"base_db": -20.0}, "3dB"), ({"number": 3}, "처음 볼륨"), ({"from_db": -9.5}, "직접 조절"),
    ],
)
def test_the_helper_does_not_trust_the_server(booth: Booth, change: dict[str, Any], problem: str) -> None:
    """서버가 잘못된 조절을 보내도 도우미가 거절한다."""
    booth.ready()
    move = {"id": 1, "number": 1, "from_db": -10.0, "to_db": -9.0, "base_db": -10.0} | change
    assert problem in booth.helper._apply(move)["problem"] and booth.console.sent == []


def test_the_stop_button_and_the_end_of_the_day(booth: Booth) -> None:
    booth.ready()
    ok(booth.approve(1.0))
    ok(booth.crew.delete("/api/sound/service"))
    booth.beat(2)
    assert booth.console.sent == [] and booth.states() == ["expired"] and booth.channel()["note"] == "볼륨 조절 제안을 시작하기 전"
    ok(booth.crew.post("/api/sound/service"))
    booth.clock.tick(4 * 3600)
    booth.beat(2)
    assert booth.look()["service"] is None and booth.approve(1.0).status_code == 409


def test_a_resting_microphone_is_never_raised(booth: Booth) -> None:
    booth.ready()
    for level, note in ((-60.0, "말소리 없음"), (-24.5, "목표와 비슷함")):
        booth.console.level[1] = level
        booth.beat()
        assert (booth.channel()["change_db"], booth.channel()["note"]) == (None, note)
    # 소리 크기를 읽지 못하는 콘솔에서는 사람이 읽은 크기를 1분 동안 쓴다.
    booth.console.levels = lambda numbers: {}  # type: ignore[method-assign]
    ok(booth.crew.put(f"/api/sound/channels/{booth.channels[0]}/level", json={"level_db": -20}))
    booth.beat()
    assert booth.channel()["change_db"] == -1.0
    booth.beat(61)
    assert booth.channel()["note"] == "콘솔에 보이는 소리 크기 입력 필요"


def test_scenes_are_suggested_and_people_switch(booth: Booth) -> None:
    scenes = [{"part": "찬양", "name": "찬양 장면"}, {"part": "설교", "name": "말씀 장면"}]
    ok(booth.crew.put("/api/sound/scenes", json={"scenes": scenes}))
    assert booth.look()["next_scene"] == {"place": 1, "part": "찬양", "name": "찬양 장면"} and booth.look()["scene"] is None
    ok(booth.crew.post("/api/sound/switches", json={"place": 1}))
    assert booth.look()["scene"]["name"] == "찬양 장면" and booth.look()["next_scene"]["part"] == "설교"
    ok(booth.crew.post("/api/sound/switches", json={"place": 2}))
    assert booth.look()["next_scene"] is None
    assert booth.crew.post("/api/sound/switches", json={"place": 9}).status_code == 409
    booth.beat(2)
    assert booth.console.sent == []
    booth.clock.tick(7 * 86400)
    assert booth.look()["next_scene"]["place"] == 1


def test_stages_and_guides(booth: Booth) -> None:
    found = booth.look()
    assert [stage["available"] for stage in found["stages"]] == [True, True, True, False]
    assert found["stages"][3]["note"] == "음향 담당자의 시험 네 번과 승인 뒤 사용"
    assert all(guide["url"].startswith(("https://support.allen-heath.com/", "https://manual.yamaha.com/")) for guide in found["guides"])


def test_there_is_no_way_to_reach_the_master_power_or_speakers(world: World) -> None:
    forbidden = re.compile("master|main|mute|power|speaker|output|auto|on$", re.IGNORECASE)
    routes = [route.path for route in api_sound.sound_router().routes]  # type: ignore[attr-defined]
    assert routes and not any(forbidden.search(path) for path in routes)
    fields = {*sound.Report.model_fields, *sound.Fader.model_fields, *sound.Done.model_fields}
    assert not any(forbidden.search(field) for field in fields)
    with world.pool.connection() as conn:
        columns = conn.execute("select column_name as name from information_schema.columns where table_name like 'sound_%%'").fetchall()
    assert columns and not any(re.search("master|mute|power|speaker|output", column["name"]) for column in columns)
    for path in (
        "/con/v/ch.0.mix.on", "/con/v/main.0.mix.lvl", "/con/v/bus.0.mix.lvl", "/con/n/ch.0.mix.lvl", "/con/v/ch.*.mix.lvl",
        "/con/v/ch.0.mix.lvl/x", "/con/v/ch.0.mix.lvl\n", "/hi/v",
    ):
        assert not ALLOWED.fullmatch(path)


def test_roles(world: World, booth: Booth) -> None:
    for role, sees, edits in (("broadcast", 200, True), ("pastor", 200, False), ("homeroom", 200, False), ("events", 200, False), (None, 403, False)):
        client = world.client(role or "none", "teacher")
        me = client.get("/api/me").json()["id"]
        ok(booth.crew.put(f"/api/teachers/{me}", json={"name": "가상", "my_password": PASSWORD, "admin": False, "roles": [role] if role else []}))
        read = client.get("/api/sound")
        assert read.status_code == sees and (sees == 403 or read.json()["can_edit"] is edits)
        for method, path, body in (
            ("PUT", "/scenes", {"scenes": []}), ("POST", "/moves", {"channel_id": booth.channels[0], "change_db": 1}),
            ("POST", "/service", None), ("DELETE", "/service", None), ("POST", "/backups", {"made_on": "2027-01-01", "kept_at": "가"}),
            ("PUT", f"/channels/{booth.channels[0]}/level", {"level_db": -20}), ("POST", "/switches", {"place": 1}),
        ):
            assert (client.request(method, f"/api/sound{path}", json=body).status_code != 403) is edits
    assert world.client("tablet", "tablet").get("/api/sound").status_code == 403


def test_modules_do_not_open_each_other(world: World, booth: Booth) -> None:
    """음향만 켜도 도우미 등록은 되지만 자막 주소는 닫혀 있고, 반대도 같다."""
    assert world.visitor().post("/api/studio/sound", json={"connected": True}).status_code == 401
    with pytest.raises(Failed) as closed:
        booth.server.ask("GET", "/work")
    assert closed.value.status == 403
    ok(booth.crew.put("/api/settings/modules", json={"on": ["captions"]}))
    with pytest.raises(Failed) as closed:
        booth.server.ask("POST", "/sound", {"connected": True})
    assert closed.value.status == 403 and booth.crew.get("/api/sound").status_code == 403
    assert booth.server.ask("GET", "/work")["delivery"] is None


def test_only_one_helper_drives_the_console(world: World, booth: Booth) -> None:
    booth.ready()
    code = ok(booth.crew.post("/api/studio/devices", json={"name": "다른 맥"}))["code"]
    visitor = world.visitor()
    other = TestServer(visitor, ok(visitor.post("/api/studio/register", json={"code": code}))["token"])
    with pytest.raises(Failed, match="다른 방송실 도우미"):
        other.ask("POST", "/sound", {"connected": True})
    assert booth.crew.delete(f"/api/sound/channels/{booth.channels[0]}").status_code == 409
    assert booth.crew.post("/api/sound/channels", json={"number": 1, "name": "가"}).status_code == 409


def test_the_sunday_board_lists_sound_only_when_it_is_on(world: World, booth: Booth) -> None:
    def item() -> list[Any]:
        with world.pool.connection() as conn:
            board = sunday.board(conn, current(conn, world.settings.church), booth.clock.now)
        return [(each["ready"], each["todo"]) for each in board["items"] if each["kind"] == "sound"]

    assert item() == [(False, "음향 장면 등록")]
    ok(booth.crew.put("/api/sound/scenes", json={"scenes": [{"part": "찬양", "name": "찬양 장면"}]}))
    assert item() == [(False, "콘솔 설정 백업")]
    ok(booth.crew.post("/api/sound/backups", json={"made_on": "2027-01-02", "kept_at": "가상 USB"}))
    assert item() == [(True, None)]
    ok(booth.crew.put("/api/settings/modules", json={"on": ["captions"]}))
    assert item() == []


# Mixing Station 연결부


class FakeMixingStation:
    """공식 문서의 OSC 읽기와 쓰기를 흉내 낸다."""

    def __init__(self) -> None:
        self.values = {"/con/v/ch.0.mix.lvl": -10.0, "/con/v/ch.31.mix.lvl": float("-inf")}
        self.got: list[bytes] = []
        self.silent = False
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(("127.0.0.1", 0))
        self.address = f"127.0.0.1:{self.socket.getsockname()[1]}"
        Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                data, sender = self.socket.recvfrom(65536)
            except OSError:
                return
            if data == b"stop":
                return
            self.got.append(data)
            path, value = decode(data)
            if value is not None:
                self.values[path] = value
            elif not self.silent and path in self.values:
                self.socket.sendto(encode("/con/v/bus.0.mix.lvl", 1.0), sender)
                self.socket.sendto(encode(path, self.values[path]), sender)

    def close(self) -> None:
        self.socket.sendto(b"stop", self.socket.getsockname())


@pytest.fixture
def station() -> Iterator[FakeMixingStation]:
    fake = FakeMixingStation()
    yield fake
    fake.close()


def test_the_wire_format() -> None:
    read = b"/con/v/ch.0.mix.lvl\0" + b",\0\0\0"
    assert encode("/con/v/ch.0.mix.lvl") == read and decode(read) == ("/con/v/ch.0.mix.lvl", None)
    assert encode("/con/v/ch.0.mix.lvl", -5) == b"/con/v/ch.0.mix.lvl\0" + b",f\0\0" + struct.pack(">f", -5)
    for broken in (b"", b"abc", b"/a\0\0,f\0\0\1"):
        assert decode(broken)[1] is None


def test_mixing_station_reads_and_sets_one_kind_of_address(station: FakeMixingStation) -> None:
    mixer = MixingStation(station.address)
    assert mixer.checked is False and mixer.levels([1]) == {}
    assert mixer.faders([1, 32]) == {1: -10.0, 32: -150.0}
    mixer.set_fader(1, -9.0)
    assert mixer.faders([1]) == {1: -9.0}
    assert {decode(data)[0] for data in station.got} == {"/con/v/ch.0.mix.lvl", "/con/v/ch.31.mix.lvl"}
    for path in ("/con/v/ch.0.mix.on", "/con/v/main.0.mix.lvl"):
        with pytest.raises(Failed, match="허용하지 않은"):
            mixer._send(path, 1.0)


def test_a_silent_or_missing_program_is_a_failure(station: FakeMixingStation) -> None:
    station.silent = True
    with pytest.raises(Failed, match="응답하지"):
        MixingStation(station.address, 0.05).faders([1])
    with pytest.raises(Failed, match="응답하지"):
        MixingStation("127.0.0.1:9", 0.05).faders([1])
    for address in ("", "9000", "127.0.0.1", "127.0.0.1:가", "127.0.0.1:99999"):
        with pytest.raises(Failed, match="콘솔 주소"):
            MixingStation(address)


def test_an_unchecked_console_says_so(booth: Booth, station: FakeMixingStation) -> None:
    station.values["/con/v/ch.1.mix.lvl"] = -5.0
    booth.helper = SoundHelper(booth.server, MixingStation(station.address), wait=lambda _: None)  # type: ignore[arg-type]
    booth.ready()
    assert booth.look()["console"]["notice"] == "실제 콘솔로 확인하지 않음"
    ok(booth.crew.put(f"/api/sound/channels/{booth.channels[0]}/level", json={"level_db": -30}))
    ok(booth.approve(1.0))
    booth.beat(2)
    assert booth.states() == ["applied"] and station.values["/con/v/ch.0.mix.lvl"] == -9.0


def test_the_connection_is_off_until_someone_enters_an_address(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = Config("https://app.test", "token", "http://127.0.0.1:1", "/자막")
    assert config.console == "" and console_file.MixingStation.checked is False
    path = tmp_path / "studio.json"
    connection.save(config, path)
    load, save = connection.load, connection.save
    monkeypatch.setattr(connection, "load", lambda: load(path))
    monkeypatch.setattr(connection, "save", lambda changed: save(changed, path))
    with pytest.raises(Failed, match="꺼져"):
        helper_file.run()
    monkeypatch.setattr("builtins.input", lambda _: "127.0.0.1:9000")
    helper_file.connect()
    assert load(path).console == "127.0.0.1:9000"


def test_a_backup_cannot_be_in_the_future(booth: Booth) -> None:
    assert booth.crew.post("/api/sound/backups", json={"made_on": "2027-01-04", "kept_at": "가"}).status_code == 422
