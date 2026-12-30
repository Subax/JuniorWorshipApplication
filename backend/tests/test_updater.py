"""업데이트 도우미의 권한, 예약, 주일 차단. 실제 스크립트의 시험은 test_maintenance.py에 있다."""

import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import backup
from app.sources import KST
from app.updater import Helper, blocked, create_updater, next_night, tell_admins
from conftest import PASSWORD, World

WEDNESDAY = datetime(2026, 12, 23, 20, tzinfo=KST)
SUNDAY = datetime(2026, 12, 27, 0, tzinfo=KST)


class FakeRunner:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.lines = ["▶ 앱을 멈추고 백업", "▶ 새 버전 설치", "업데이트가 완료되었습니다."]
        self.works = True
        self.hold = threading.Event()
        self.hold.set()

    def run(self, command: list[str], on_line: Callable[[str], None]) -> bool:
        self.commands.append(command)
        for line in self.lines:
            on_line(line)
        self.hold.wait(5)
        return self.works


class Desk:
    def __init__(self, world: World, folder: Path) -> None:
        self.now = WEDNESDAY
        self.runner = FakeRunner()
        self.file = folder / "run" / "state.json"
        self.world = world
        self.helper = self.open()

    def open(self) -> Helper:
        settings = self.world.settings
        return Helper(self.file, self.runner, lambda: self.now, lambda action, done: tell_admins(settings, action, done))

    def client(self, login_id: str = "admin", role: Any = "admin") -> TestClient:
        client = TestClient(create_updater(self.world.settings, self.helper, self.runner))
        client.cookies = self.world.client(login_id, role).cookies
        return client


@pytest.fixture
def desk(world: World, tmp_path: Path) -> Desk:
    world.settings = replace(world.settings, backup_dir=tmp_path / "ssd")
    (tmp_path / "ssd").mkdir()
    return Desk(world, tmp_path)


def job(client: TestClient, **values: Any) -> httpx.Response:
    return client.post("/maintenance/jobs", json={"action": "update", "password": PASSWORD, **values})


def test_only_an_admin_with_the_password_starts_a_job(world: World, desk: Desk) -> None:
    assert job(TestClient(create_updater(world.settings, desk.helper, desk.runner))).status_code == 401
    assert job(desk.client("park", "teacher")).status_code == 403
    admin = desk.client()
    assert job(admin, password="wrong").status_code == 403
    assert job(admin, action="shell").status_code == 422
    assert desk.runner.commands == []
    assert job(admin).status_code == 202
    desk.helper.wait()
    assert desk.runner.commands == [["update"]]
    done = admin.get("/maintenance/status").json()["job"]
    assert (done["state"], [step["title"] for step in done["steps"]], done["message"]) == (
        "done", ["앱을 멈추고 백업", "새 버전 설치"], "업데이트가 완료되었습니다.",
    )
    switched = world.client()
    switched.post("/api/student-screen")
    admin.cookies = switched.cookies
    assert job(admin).status_code == 403


def test_only_the_admin_who_started_the_job_sees_it_without_the_database(world: World, desk: Desk) -> None:
    admin = desk.client()
    desk.runner.hold.clear()
    assert job(admin).status_code == 202
    broken = replace(world.settings, database_url="postgresql://jw:jw@localhost:1/none")
    for cookies, seen in (({"jw_job": admin.cookies["jw_job"]}, True), ({"jw_session": admin.cookies["jw_session"]}, False), ({"jw_job": "x"}, False), ({}, False)):
        client = TestClient(create_updater(broken, desk.helper, desk.runner), cookies=cookies)
        assert "점검 진행 상황" in client.get("/maintenance/").text
        status = client.get("/maintenance/status")
        if seen:
            assert status.json()["job"]["label"] == "업데이트"
        else:
            assert (status.status_code, status.json()) == (403, {"detail": "점검 중입니다. 잠시 후 다시 시도해 주세요."})
    client.cookies.set("jw_session", "x")
    assert client.get("/maintenance/version").status_code == 503
    desk.runner.hold.set()
    desk.helper.wait()


def test_the_view_cookie_belongs_to_one_job(world: World, desk: Desk) -> None:
    admin, other = desk.client(), desk.client("second", "admin")
    job(admin, action="backup")
    desk.helper.wait()
    # 다른 관리자도 로그인이 살아 있으면 본다. 로그인도 쿠키도 없으면 점검 중인지조차 자세히 알리지 않는다.
    assert other.get("/maintenance/status").json()["job"]["label"] == "백업"
    stranger = TestClient(create_updater(world.settings, desk.helper, desk.runner))
    assert stranger.get("/maintenance/status").json() == {"detail": "지금은 점검 중이 아닙니다."}
    teacher = desk.client("park", "teacher")
    assert teacher.get("/maintenance/status").status_code == 403
    old = admin.cookies["jw_job"]
    assert desk.open().shows(old)  # 도우미가 다시 시작되어도 이어진다.
    assert old not in desk.file.read_text() and "viewer" not in admin.get("/maintenance/status").text
    job(other, action="backup")
    desk.helper.wait()
    assert not desk.helper.shows(old) and desk.helper.shows(other.cookies["jw_job"])


def test_one_job_at_a_time(desk: Desk) -> None:
    admin = desk.client()
    desk.runner.hold.clear()
    assert job(admin, action="restart").status_code == 202
    assert job(admin, action="backup").status_code == 409
    assert admin.get("/maintenance/version").status_code == 409
    desk.runner.hold.set()
    desk.helper.wait()
    assert job(admin, action="backup").status_code == 202


@pytest.mark.parametrize(
    ("now", "night"),
    [
        (datetime(2026, 12, 23, 20, tzinfo=KST), datetime(2026, 12, 24, 3, tzinfo=KST)),
        (datetime(2026, 12, 23, 1, tzinfo=KST), datetime(2026, 12, 23, 3, tzinfo=KST)),
        # 토요일 밤에 예약하면 주일을 건너뛰고 월요일 새벽에 설치한다.
        (datetime(2026, 12, 26, 22, tzinfo=KST), datetime(2026, 12, 28, 3, tzinfo=KST)),
    ],
)
def test_night_means_three_in_the_morning_but_never_sunday(now: datetime, night: datetime) -> None:
    assert next_night(now) == night


def test_nothing_is_installed_on_sunday_morning(desk: Desk) -> None:
    hours = [hour for hour in range(24) if blocked(SUNDAY + timedelta(hours=hour))]
    assert hours == list(range(14))
    assert not blocked(SUNDAY - timedelta(minutes=1))
    desk.now = SUNDAY + timedelta(hours=10)
    admin = desk.client()
    refused = job(admin)
    assert refused.status_code == 409 and "주일" in refused.json()["detail"]
    assert admin.get("/maintenance/status").json()["install_blocked"] is True
    assert job(admin, action="backup").status_code == 202
    desk.now = SUNDAY + timedelta(hours=14)
    desk.helper.wait()
    assert job(admin).status_code == 202


def test_a_reservation_survives_a_restart_and_runs_once(desk: Desk) -> None:
    admin = desk.client()
    assert job(admin, when="night").json()["scheduled_at"] == "2026-12-24T03:00:00+09:00"
    assert job(admin, action="restart", when="night").status_code == 422
    again = desk.open()
    again.tick()
    assert desk.runner.commands == []
    desk.now = datetime(2026, 12, 24, 3, 0, 10, tzinfo=KST)
    again.tick()
    again.wait()
    again.tick()
    assert desk.runner.commands == [["update"]]
    assert again.status()["scheduled_at"] is None


def test_a_missed_night_moves_to_the_next_one(desk: Desk) -> None:
    desk.helper.schedule()
    desk.now = datetime(2026, 12, 24, 9, tzinfo=KST)
    desk.helper.tick()
    assert desk.runner.commands == []
    assert desk.helper.status()["scheduled_at"] == "2026-12-25T03:00:00+09:00"
    assert desk.client().post("/maintenance/schedule/cancel").json()["scheduled_at"] is None


def test_an_interrupted_job_is_rolled_back_when_the_mac_comes_back(desk: Desk) -> None:
    desk.runner.hold.clear()
    desk.helper.start(["update"])
    again = desk.open()
    desk.runner.hold.set()
    desk.helper.wait()
    again.recover()
    again.wait()
    assert desk.runner.commands == [["update"], ["recover"]]
    calm = desk.open()
    calm.recover()
    calm.wait()
    assert len(desk.runner.commands) == 2


def test_failure_reaches_the_admins_until_it_works(world: World, desk: Desk) -> None:
    admin = desk.client()
    desk.runner.works = False
    job(admin, action="backup")
    desk.helper.wait()
    assert admin.get("/maintenance/status").json()["job"]["state"] == "failed"
    assert [todo["title"] for todo in world.client().get("/api/todos").json()] == ["백업 작업을 마치지 못했습니다"]
    desk.runner.works = True
    job(admin, action="backup")
    desk.helper.wait()
    assert world.client().get("/api/todos").json() == []


def test_changes_are_shown_by_commit_title(desk: Desk) -> None:
    desk.runner.lines = ["now\t2026-12-20\t지금 버전", "new\t2026-12-22\t설정 화면 추가", "new\t2026-12-21\t출석 화면 수정"]
    admin = desk.client()
    assert admin.get("/maintenance/version").json() == {
        "current": {"date": "2026-12-20", "title": "지금 버전"},
        "changes": [{"date": "2026-12-22", "title": "설정 화면 추가"}, {"date": "2026-12-21", "title": "출석 화면 수정"}],
        "error": None,
    }
    desk.runner.lines, desk.runner.works = ["저장소를 읽을 권한이 없습니다."], False
    assert admin.get("/maintenance/version").json()["error"] == "저장소를 읽을 권한이 없습니다."


def test_restore_takes_only_a_listed_backup(world: World, desk: Desk) -> None:
    made = backup.run(world.settings, WEDNESDAY)
    admin = desk.client()
    [listed] = admin.get("/maintenance/backups").json()["backups"]
    assert listed["name"] == made.name
    assert job(admin, action="restore", backup=made.name).status_code == 422
    assert job(admin, action="restore", backup="../ssd", confirm="복원").status_code == 422
    assert job(admin, action="restore", backup=made.name, confirm="복원").status_code == 202
    desk.helper.wait()
    assert desk.runner.commands == [["restore", str(made)]]
    made.parent.rename(made.parent.with_name("unplugged"))
    assert "찾을 수 없습니다" in admin.get("/maintenance/backups").json()["error"]


def test_the_app_forwards_to_the_helper_or_says_it_is_off(world: World) -> None:
    world.settings = replace(world.settings, updater_port=1)
    assert world.visitor().get("/maintenance/status").status_code == 503


def test_a_server_run_by_docker_explains_that_the_mac_does_the_updates(world: World) -> None:
    world.settings = replace(world.settings, updater_port=0)
    answer = world.client().get("/maintenance/status")
    assert answer.status_code == 501
    assert "jw.sh" in answer.json()["detail"]
