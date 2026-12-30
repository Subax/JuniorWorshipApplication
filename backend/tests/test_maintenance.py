"""가짜 launchd와 진짜 스크립트, 진짜 앱, 진짜 데이터베이스로 업데이트와 복구를 끝까지 실행한다.

uv와 npm만 가짜다. sudo를 부르면 실패한다.
"""

import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from cryptography.fernet import Fernet
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import auth
from app.auth import add_teacher
from app.config import BACKEND
from app.db import open_pool
from conftest import DATABASE_URL, PASSWORD, STRONG_SCRYPT

REPO = BACKEND.parent
UV = f"""#!/bin/bash
# 진짜 uv처럼 명령을 아래 프로그램으로 실행한다.
if [ "$1" = sync ]; then mkdir -p .venv/bin; ln -sf {sys.executable} .venv/bin/python; exit 0; fi
shift
while [ "${{1#--}}" != "$1" ]; do
  if [ "$1" = --env-file ]; then set -a; . "$2"; set +a; shift; fi
  shift
done
[ "$1" = uvicorn ] || shift
[ "$1" = uvicorn ] && set -- -m "$@"
{sys.executable} "$@"
"""
NPM = """#!/bin/bash
[ "$1" = run ] || exit 0
[ ! -e fail-build ] || exit 1
mkdir -p dist; cp page.html dist/index.html
"""


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class Mac:
    """KeepAlive처럼 종료된 프로그램을 바로 다시 시작하는 가짜 launchd."""

    def __init__(self, root: Path) -> None:
        self.home, self.origin, self.repo = root / "home", root / "origin", root / "app"
        self.ports = {name: free_port() for name in ("app", "album", "updater")}
        self.database = f"{conninfo_to_dict(DATABASE_URL)['dbname']}_mac"
        self.url = make_conninfo(DATABASE_URL, dbname=self.database)
        login = conninfo_to_dict(DATABASE_URL)
        tools = root / "brew" / "bin"
        tools.mkdir(parents=True)
        for name, text in (("uv", UV), ("npm", NPM), ("sudo", f"#!/bin/bash\ntouch {root}/sudo-used\nexit 1\n")):
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)
        self.env = {
            **os.environ, "HOMEBREW_PREFIX": str(root / "brew"), "JW_HOME": str(self.home), "JW_HEALTH_SECONDS": "15",
            "JW_APP_PORT": str(self.ports["app"]), "JW_ALBUM_PORT": str(self.ports["album"]), "UPDATER_PORT": str(self.ports["updater"]),
            "PGUSER": str(login["user"]), "PGPASSWORD": str(login["password"]),
            "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@virtual.test", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@virtual.test",
        }
        self.sudo_used = root / "sudo-used"
        self.stopping = False
        self.viewer: dict[str, str] = {}
        """작업을 시작한 관리자의 브라우저에 남은 쿠키."""
        self.processes: dict[str, subprocess.Popen[bytes]] = {}
        self.threads: list[threading.Thread] = []

    def install(self) -> None:
        self.origin.mkdir()
        shutil.copytree(BACKEND / "app", self.origin / "backend" / "app", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(REPO / "deploy", self.origin / "deploy")
        for name in ("church.toml", "textbook.toml"):
            shutil.copy(BACKEND / name, self.origin / "backend" / name)
        (self.origin / "frontend").mkdir()
        (self.origin / "frontend" / "page.html").write_text("화면 1")
        (self.origin / ".gitignore").write_text("frontend/dist/\n.venv/\n__pycache__/\ndata/\n")
        self.git(self.origin, "init", "-q", "-b", "main")
        self.commit("첫 버전")
        self.git(self.origin.parent, "clone", "-q", str(self.origin), str(self.repo))
        (self.home / "backups").mkdir(parents=True)
        (self.home / "settings.env").write_text(
            f"DATABASE_URL={DATABASE_URL.rsplit('/', 1)[0]}/{self.database}\nFACE_KEY={Fernet.generate_key().decode()}\n"
            f'DATA_DIR="{self.home}/data"\nBACKUP_DIR="{self.home}/backups"\nSECURE_COOKIES=0\n'
        )
        for folder, command in (("backend", ["uv", "sync"]), ("frontend", ["npm", "run", "build"])):
            subprocess.run([str(self.origin.parent / "brew" / "bin" / command[0]), *command[1:]], cwd=self.repo / folder, check=True)

    def git(self, folder: Path, *command: str) -> str:
        return subprocess.run(["git", *command], cwd=folder, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, title: str) -> str:
        self.git(self.origin, "add", "-A")
        self.git(self.origin, "commit", "-qm", title)
        return self.git(self.origin, "rev-parse", "HEAD")

    def head(self) -> str:
        return self.git(self.repo, "rev-parse", "HEAD")

    def turn_on(self) -> None:
        self.stopping = False
        self.threads = [threading.Thread(target=self._keep_alive, args=(name,)) for name in ("app", "album", "worker", "updater")]
        for thread in self.threads:
            thread.start()

    def turn_off(self) -> None:
        """정전처럼 모든 프로그램을 한꺼번에 끈다."""
        self.stopping = True
        for process in self.processes.values():
            self._kill(process)
        for thread in self.threads:
            thread.join()

    def _keep_alive(self, name: str) -> None:
        with (self.home / f"{name}.log").open("ab") as log:
            while not self.stopping:
                process = subprocess.Popen(
                    ["/bin/bash", str(self.repo / "deploy" / "run.sh"), name], env=self.env, stdout=log, stderr=log, start_new_session=True
                )
                self.processes[name] = process
                process.wait()
                self._kill(process)  # launchd도 남은 프로그램을 함께 정리한다.
                time.sleep(0.3)

    @staticmethod
    def _kill(process: subprocess.Popen[bytes]) -> None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):  # macOS는 이미 끝난 묶음에 PermissionError를 낸다.
            pass

    def ask(self, path: str, port: str = "app", cookies: dict[str, str] | None = None) -> httpx.Response | None:
        cookies = self.viewer if cookies is None else cookies
        try:
            return httpx.get(f"http://127.0.0.1:{self.ports[port]}{path}", timeout=5, trust_env=False, cookies=cookies)
        except httpx.HTTPError:
            return None

    def opened(self) -> bool:
        return all((answer := self.ask("/api/church", port)) is not None and answer.status_code == 200 for port in ("app", "album"))

    def until(self, ready: Callable[[], bool], seconds: int = 60) -> None:
        for _ in range(seconds * 5):
            if ready():
                return
            time.sleep(0.2)
        raise AssertionError("\n".join(f"== {p.name}\n{p.read_text()[-3000:]}" for p in (*self.home.glob("*.log"), *self.home.glob("logs/*.log"))))

    def start(self, **body: Any) -> None:
        with httpx.Client(base_url=f"http://127.0.0.1:{self.ports['app']}", trust_env=False, timeout=20) as browser:
            assert browser.post("/api/login", json={"login_id": "admin", "password": PASSWORD}).status_code == 200
            for _ in range(50):
                answer = browser.post("/maintenance/jobs", json={"password": PASSWORD, **body})
                if answer.status_code not in (409, 503):  # 업데이트 직후에는 도우미도 새 버전으로 바뀐다.
                    break
                time.sleep(0.2)
            assert answer.status_code == 202, answer.text
            self.viewer = {"jw_job": browser.cookies["jw_job"]}

    def job(self) -> dict[str, Any]:
        answer = self.ask("/maintenance/status", "updater")
        found = answer.json()["job"] if answer else None
        return dict(found) if found else {"state": "none"}

    def finish(self) -> dict[str, Any]:
        seen: list[dict[str, Any]] = []

        def ended() -> bool:
            seen.append(self.job())
            return seen[-1]["state"] in ("done", "failed")

        self.until(ended, 90)
        self.until(self.opened)
        return seen[-1]

    def rows(self, query: str) -> list[Any]:
        with psycopg.connect(self.url) as conn:
            return conn.execute(query).fetchall()  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def mac(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Mac]:
    mac = Mac(tmp_path_factory.mktemp("mac"))

    def drop_all() -> None:
        with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
            for (name,) in conn.execute("select datname from pg_database where datname like %s", (f"{mac.database}%",)).fetchall():
                conn.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(name)))

    drop_all()
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        conn.execute(sql.SQL("create database {}").format(sql.Identifier(mac.database)))
    mac.install()
    mac.turn_on()
    try:
        mac.until(mac.opened)
        with pytest.MonkeyPatch.context() as patch, open_pool(mac.url) as pool, pool.connection() as conn:
            patch.setattr(auth, "_scrypt", STRONG_SCRYPT)  # 다른 프로그램으로 실행되는 진짜 앱이 확인한다.
            add_teacher(conn, "admin", "가상 관리자", PASSWORD, "admin", None)
            conn.execute("insert into students (name, first_grade_year, consent_signed_on) values ('가상 하늘', 2024, '2026-12-01')")
        yield mac
    finally:
        mac.turn_off()
        drop_all()


def fill_intake(conn: psycopg.Connection[Any]) -> None:
    """신청을 받는 중인 교회의 접수함에 신청 한 건을 넣는다."""
    conn.execute("insert into church_settings (key, value) values ('modules', '{\"on\": [\"orders\"]}')")
    conn.execute(
        """insert into offers (kind, name, price, closes_on, token, created_by, opened_at)
           select 'book', '가상 QT책', 12000, current_date + 7, 'virtual-token', min(id), now() from teachers"""
    )
    conn.execute(
        """insert into intake.orders (receipt_hash, offer_id, child_name, grade, phone, quantity)
           select 'x', id, '가상 노을', 3, '01000000001', 1 from offers"""
    )


NAMES = "select name from students order by name"


def test_a_new_version_is_installed_while_progress_stays_visible(mac: Mac) -> None:
    (mac.origin / "backend/app/migrations/900_virtual.sql").write_text("create table virtual_things (id int);")
    (mac.origin / "frontend/page.html").write_text("화면 2")
    wanted = mac.commit("가상 새 기능 추가")
    seen: list[tuple[int, bool]] = []
    strangers: list[tuple[int, Any]] = []
    mac.start(action="update")

    jobs: list[dict[str, Any]] = []

    def finished() -> bool:
        church, status = mac.ask("/api/church"), mac.ask("/maintenance/status")
        if church is not None and church.status_code == 503 and status is not None:
            seen.append((status.status_code, bool(status.json()["job"]["steps"])))
            if (other := mac.ask("/maintenance/status", cookies={"jw_job": "x", "jw_session": "x"})) is not None:
                strangers.append((other.status_code, other.json()))
        jobs.append(mac.job())
        return jobs[-1]["state"] in ("done", "failed")

    mac.until(finished, 90)
    assert (jobs[-1]["state"], jobs[-1]["message"]) == ("done", "업데이트가 완료되었습니다: 가상 새 기능 추가")
    assert (200, True) in seen
    assert (403, {"detail": "점검 중입니다. 잠시 후 다시 시도해 주세요."}) in strangers and {status for status, _ in strangers} == {403}
    assert mac.head() == wanted
    assert mac.rows("select to_regclass('virtual_things')::text") == [("virtual_things",)]
    assert (mac.repo / "frontend/dist/index.html").read_text() == "화면 2"
    assert mac.rows(NAMES) == [("가상 하늘",)]
    mac.until(mac.opened)


def test_a_broken_version_returns_to_the_old_code_and_data(mac: Mac) -> None:
    before, users = mac.head(), mac.rows("select login_id from teachers")
    main = mac.origin / "backend/app/main.py"
    good = main.read_text()
    worker = mac.origin / "backend/app/worker.py"
    steady = worker.read_text()
    main.write_text(good + "\n\ndef build() -> FastAPI:  # type: ignore[no-redef]\n    _open()\n    raise RuntimeError('시작 실패')\n")
    # 새 버전이 정상인지 확인하기 전에 안내를 보내거나 신청을 받으면, 이전 자료로 돌아갈 때 두 번 보내거나 신청을 잃는다.
    early = mac.home / "worker-started-early"
    worker.write_text(steady.replace("def main() -> None:", f"def main() -> None:\n    open({str(early)!r}, 'w').close()", 1))
    assert worker.read_text() != steady
    with psycopg.connect(mac.url) as conn:
        fill_intake(conn)
    # 넣은 신청을 작업 처리기가 옮길 때까지 기다린 뒤 업데이트한다.
    mac.until(lambda: mac.rows("select number from orders") == [(1,)], 30)
    (mac.origin / "backend/app/migrations/901_broken.sql").write_text("delete from students; create table broken_things (id int);")
    (mac.origin / "frontend/page.html").write_text("화면 3")
    mac.commit("가상 고장 난 버전")
    mac.start(action="update")
    done = mac.finish()
    assert done["state"] == "failed" and "이전 버전으로 돌아왔습니다" in done["message"]
    assert mac.head() == before
    assert mac.rows(NAMES) == [("가상 하늘",)] and mac.rows("select login_id from teachers") == users
    assert mac.rows("select to_regclass('broken_things')::text") == [(None,)]
    assert not early.exists()
    assert mac.rows("select child_name from personal.order_people") == [("가상 노을",)]
    # 돌아온 자료에서도 교회 밖에 열린 서버의 역할이 신청을 읽고 원고 접수함에 넣을 수 있다.
    form = mac.ask("/api/order-form/virtual-token", "album")
    assert form is not None and form.status_code == 200 and form.json()["name"] == "가상 QT책"
    assert (mac.repo / "frontend/dist/index.html").read_text() == "화면 2"
    assert not (mac.home / "run/maintenance").exists() and not (mac.home / "run/journal").exists()
    mac.until(lambda: mac.rows("select title from todos where key like 'maintenance:%'") == [("업데이트 작업을 마치지 못했습니다",)], 10)

    main.write_text(good)
    worker.write_text(steady)
    (mac.origin / "backend/app/migrations/901_broken.sql").unlink()
    mac.commit("가상 고장 수리")


def test_a_failed_build_returns_too(mac: Mac) -> None:
    before = mac.head()
    (mac.origin / "frontend/fail-build").touch()
    mac.commit("가상 화면 오류")
    mac.start(action="update")
    assert mac.finish()["state"] == "failed"
    assert mac.head() == before and mac.rows(NAMES) == [("가상 하늘",)]
    (mac.origin / "frontend/fail-build").unlink()
    mac.commit("가상 화면 수리")


def test_power_loss_during_an_update_is_repaired(mac: Mac) -> None:
    before = mac.head()
    mac.start(action="update")
    mac.until(lambda: (mac.home / "run/journal").exists() and "snapshot=" in (mac.home / "run/journal").read_text())
    mac.turn_off()
    # 점검 파일이 남은 채로 다시 켜진다.
    if not (mac.home / "run/maintenance").exists():
        (mac.home / "run/maintenance").write_text("1")
    mac.turn_on()
    mac.until(lambda: mac.job().get("action") == "recover")
    done = mac.finish()
    assert "이전 버전으로 돌아왔습니다" in done["message"]
    assert mac.head() == before and mac.rows(NAMES) == [("가상 하늘",)]


def test_restore_brings_back_the_backup_and_a_bad_one_changes_nothing(mac: Mac) -> None:
    mac.start(action="backup")
    assert mac.finish()["state"] == "done"
    made = sorted(path.name for path in (mac.home / "backups").iterdir())[-1]
    with psycopg.connect(mac.url) as conn:
        conn.execute("insert into students (name, first_grade_year, consent_signed_on) values ('가상 바다', 2024, '2026-12-01')")
        conn.execute("select audit.record(min(id), '백업 뒤의 열람', '', '{}', false) from teachers")
    damaged = mac.home / "backups" / "2026-01-01_030000"
    damaged.mkdir()
    (damaged / "database.dump").write_text("깨진 백업")
    mac.start(action="restore", backup=damaged.name, confirm="복원")
    done = mac.finish()
    assert (done["state"], done["message"]) == ("failed", "복원하지 못해 원래 자료로 돌아왔습니다.")
    assert mac.rows(NAMES) == [("가상 바다",), ("가상 하늘",)]
    # 보관 기간이 지난 백업도, 복원 전에 하는 백업이 먼저 지우지 않는다.
    assert damaged.exists()

    mac.start(action="restore", backup=made, confirm="복원")
    assert mac.finish()["state"] == "done"
    assert mac.rows(NAMES) == [("가상 하늘",)]
    # 이전 자료로 바꿔도 그 뒤의 열람 기록은 남는다.
    assert len(mac.rows("select 1 from audit.access_log where action = '백업 뒤의 열람'")) == 1
    left = mac.rows(f"select datname from pg_database where datname like '{mac.database}_before%'")
    assert left == []


def test_a_failed_backup_leaves_everything_as_it_was(mac: Mac) -> None:
    before, disk = mac.head(), mac.home / "backups"
    disk.rename(mac.home / "unplugged")
    try:
        mac.start(action="update")
        done = mac.finish()
    finally:
        (mac.home / "unplugged").rename(disk)
    assert done["state"] == "failed" and "업데이트하지 않았습니다" in done["message"]
    assert mac.head() == before and mac.rows(NAMES) == [("가상 하늘",)]


def test_restart_replaces_the_processes(mac: Mac) -> None:
    before = (mac.home / "run/app.pid").read_text()
    mac.start(action="restart")
    assert mac.finish()["message"] == "앱이 다시 시작되었습니다."
    assert (mac.home / "run/app.pid").read_text() != before


def test_fetch_problems_are_explained_and_nothing_stops(mac: Mac) -> None:
    def check() -> tuple[int, str]:
        made = subprocess.run(["/bin/bash", str(mac.repo / "deploy/update.sh"), "check"], env=mac.env, capture_output=True, text=True)
        return made.returncode, made.stdout

    code, text = check()
    assert code == 0 and "new\t" in text and "가상 화면 수리" in text
    git = mac.origin.parent / "brew/bin/git"
    for message, reason in (("remote: Repository not found.", "권한이 없습니다"), ("Could not resolve host: x", "인터넷"), ("이상한 오류", "확인하지 못했습니다")):
        git.write_text(f'#!/bin/bash\n[ "$1" = fetch ] && {{ echo "fatal: {message}" >&2; exit 128; }}\nexec {shutil.which("git")} "$@"\n')
        git.chmod(0o755)
        code, text = check()
        assert code == 1 and reason in text
    git.unlink()
    assert mac.opened()
    assert not mac.sudo_used.exists()
