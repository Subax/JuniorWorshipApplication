"""업데이트 도우미: python -m app.updater

앱과 따로 실행되어 앱이 멈춘 동안에도 진행 상황을 보여 준다. 할 수 있는 일은 업데이트, 백업, 복원, 다시 시작뿐이며
실제 작업은 deploy/update.sh가 한다. 이 맥 안에서만 접속되고, 밖에서는 Caddy나 앱이 /maintenance/*를 전달한다.

앱이 멈춘 동안에는 로그인을 확인할 수 없다. 그래서 작업을 시작한 관리자의 브라우저에 그 작업만 볼 수 있는 값을 쿠키로 맡긴다.
그 쿠키도 관리자 로그인도 없으면 점검 중이라는 것만 알려 준다.
"""

import json
import logging
import os
import secrets
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

import psycopg
import uvicorn
from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from psycopg.rows import DictRow, dict_row
from pydantic import BaseModel, Field

from app import auth, backup, guard, permissions, todos
from app.auth import Teacher
from app.config import BACKEND, Settings, settings_from_env
from app.db import Conn, log_access
from app.deps import confirm_password
from app.sources import KST

log = logging.getLogger(__name__)

Action = Literal["update", "backup", "restore", "restart"]
LABELS = {"update": "업데이트", "backup": "백업", "restore": "복원", "restart": "다시 시작", "recover": "이전 상태로 복구"}
NIGHT = 3
"""예약한 업데이트를 시작하는 시각."""
SUNDAY, WORSHIP_OVER = 6, 14
VIEW_COOKIE = "jw_job"
VIEW_S = 86400
AT_ONCE = 4
"""로그인을 확인하려고 한꺼번에 여는 데이터베이스 연결. 이 주소에 요청이 몰려도 앱이 쓸 연결을 남긴다."""
WAITING = "점검 중입니다. 잠시 후 다시 시도해 주세요."
LATE = timedelta(hours=2)
"""맥이 꺼져 있어 이보다 늦었으면 낮에 시작하지 않고 다음 새벽으로 미룬다."""


class Runner(Protocol):
    def run(self, command: list[str], on_line: Callable[[str], None]) -> bool:
        """update.sh를 실행하며 한 줄씩 알려 준다. 성공하면 True."""


class ScriptRunner:
    def __init__(self, script: Path, log_file: Path) -> None:
        self._script = script
        self._log_file = log_file

    def run(self, command: list[str], on_line: Callable[[str], None]) -> bool:
        self._log_file.parent.mkdir(parents=True, exist_ok=True)
        with self._log_file.open("a", encoding="utf-8") as record:
            record.write(f"\n== {datetime.now(KST):%Y-%m-%d %H:%M:%S} {' '.join(command)}\n")
            record.flush()
            # 도구의 오류 문구에는 자료의 내용이 섞일 수 있어 화면에 보내지 않고 기록 파일에만 남긴다.
            process = subprocess.Popen(
                ["/bin/bash", str(self._script), *command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=record, text=True
            )
            assert process.stdout is not None
            for line in process.stdout:
                record.write(line)
                record.flush()
                if line.strip():
                    on_line(line.strip())
            return process.wait() == 0


def blocked(now: datetime) -> bool:
    """주일 0시부터 14시까지는 새 버전을 설치하지 않는다."""
    return now.weekday() == SUNDAY and now.hour < WORSHIP_OVER


def next_night(now: datetime) -> datetime:
    night = now.replace(hour=NIGHT, minute=0, second=0, microsecond=0)
    while night <= now or blocked(night):
        night += timedelta(days=1)
    return night


class Helper:
    """한 번에 한 가지 일만 한다. 상태는 파일에 남아 도우미가 다시 시작되어도 이어진다."""

    def __init__(
        self, state_file: Path, runner: Runner, clock: Callable[[], datetime], finished: Callable[[str, bool], None]
    ) -> None:
        self._file = state_file
        self._runner = runner
        self._clock = clock
        self._finished = finished
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        try:
            saved = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self._job: dict[str, Any] | None = saved.get("job")
        self._scheduled_at: str | None = saved.get("scheduled_at")
        self._viewer: str = saved.get("viewer", "")
        """이 작업을 시작한 브라우저의 쿠키 값의 해시."""

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "job": json.loads(json.dumps(self._job)),
                "scheduled_at": self._scheduled_at,
                "install_blocked": blocked(self._clock()),
            }

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def shows(self, token: str | None) -> bool:
        """이 작업을 시작한 관리자의 브라우저인지."""
        return bool(token and self._viewer) and secrets.compare_digest(auth.digest(token or "").hex(), self._viewer)

    def start(self, command: list[str], viewer: str = "") -> None:
        """viewer는 진행 상황을 볼 브라우저에 맡길 값. 예약과 복구처럼 시작한 브라우저가 없으면 비워 둔다."""
        with self._lock:
            if self.running():
                raise HTTPException(409, "다른 작업이 진행 중입니다. 끝난 뒤 다시 시도해 주세요.")
            if command[0] == "update" and blocked(self._clock()):
                raise HTTPException(409, "주일 오전에는 업데이트할 수 없습니다. 오후 2시 이후에 다시 시도해 주세요.")
            self._job = {
                "action": command[0], "label": LABELS[command[0]], "state": "running", "steps": [], "message": None,
                "started_at": self._clock().isoformat(), "finished_at": None,
            }
            if command[0] == "update":
                self._scheduled_at = None
            if command[0] != "recover":  # 복구는 이어지는 작업이므로 보던 사람이 계속 본다.
                self._viewer = auth.digest(viewer).hex() if viewer else ""
            self._save()
            self._thread = threading.Thread(target=self._work, args=(command,), daemon=True)
            self._thread.start()

    def schedule(self) -> str:
        with self._lock:
            self._scheduled_at = next_night(self._clock()).isoformat()
            self._save()
            return self._scheduled_at

    def cancel(self) -> None:
        with self._lock:
            self._scheduled_at = None
            self._save()

    def tick(self) -> None:
        """예약한 시각이 되면 시작한다."""
        with self._lock:
            if self._scheduled_at is None or self.running():
                return
            now, due = self._clock(), datetime.fromisoformat(self._scheduled_at)
            if now < due:
                return
            if blocked(now) or now - due > LATE:
                self.schedule()
            else:
                self.start(["update"])

    def recover(self) -> None:
        """작업 도중 맥이 꺼졌으면 이전 상태로 돌린다. 도우미가 켜질 때 한 번 실행한다."""
        interrupted = self._job is not None and self._job["state"] == "running"
        if interrupted or any((self._file.parent / name).exists() for name in ("maintenance", "journal")):
            self.start(["recover"])

    def wait(self) -> None:
        if self._thread is not None:
            self._thread.join()

    def _work(self, command: list[str]) -> None:
        try:
            done = self._runner.run(command, self._heard)
        except Exception:
            log.exception("작업을 실행하지 못했습니다.")
            done = False
        with self._lock:
            assert self._job is not None
            self._job["state"] = "done" if done else "failed"
            self._job["finished_at"] = self._clock().isoformat()
            if not done and not self._job["message"]:
                self._job["message"] = "작업을 마치지 못했습니다. 업데이트 기록(update.log)을 확인해 주세요."
            self._save()
        self._finished(command[0], done)

    def _heard(self, line: str) -> None:
        with self._lock:
            assert self._job is not None
            if line.startswith("▶"):
                self._job["steps"].append({"title": line.removeprefix("▶").strip(), "at": self._clock().isoformat()})
            else:
                self._job["message"] = line
            self._save()

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        partial = self._file.with_suffix(".part")
        state = {"job": self._job, "scheduled_at": self._scheduled_at, "viewer": self._viewer}
        partial.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        os.replace(partial, self._file)


class JobBody(BaseModel):
    action: Action
    password: str = Field(max_length=200)
    when: Literal["now", "night"] = "now"
    """night는 업데이트에만 쓴다. 다음 새벽 3시에 설치한다."""
    backup: str = ""
    """복원할 백업의 이름."""
    confirm: str = ""
    """복원할 때 직접 입력하는 '복원'."""


def create_updater(settings: Settings, helper: Helper, runner: Runner) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_exception_handler(RequestValidationError, guard.invalid)
    guard.protect(app, guard.work_rules(settings))
    seats = threading.BoundedSemaphore(AT_ONCE)

    def token(jw_session: Annotated[str | None, Cookie()] = None) -> str:
        """데이터베이스에 연결하기 전에 먼저 확인한다."""
        if not jw_session:
            raise HTTPException(401, "로그인이 필요합니다.")
        return jw_session

    def database(_: Annotated[str, Depends(token)]) -> Iterator[Conn]:
        # 복원하는 동안 자료가 통째로 바뀌므로 연결을 남겨 두지 않는다.
        if not seats.acquire(timeout=2):
            raise HTTPException(503, WAITING)
        try:
            with open_once(settings) as conn:
                yield conn
        except psycopg.OperationalError:
            raise HTTPException(503, WAITING) from None
        finally:
            seats.release()

    Db = Annotated[Conn, Depends(database, scope="function")]  # deps.Db와 같이 저장이 끝난 뒤에 답한다.

    def admin(conn: Db, session: Annotated[str, Depends(token)]) -> Teacher:
        account = auth.who_is(conn, session)
        if account is None:
            raise HTTPException(401, "로그인이 필요합니다.")
        if not permissions.is_admin(account) or account.password_temporary:
            raise HTTPException(403, "관리자 권한이 필요합니다.")
        return account

    Admin = Annotated[Teacher, Depends(admin)]

    @app.get("/maintenance/")
    def read_page() -> HTMLResponse:
        return HTMLResponse(PAGE)

    @app.get("/maintenance/page.js")
    def read_script() -> Response:
        return Response(SCRIPT, media_type="text/javascript")

    @app.get("/maintenance/page.css")
    def read_style() -> Response:
        return Response(STYLE, media_type="text/css")

    @app.get("/maintenance/status")
    def read_status(
        jw_job: Annotated[str | None, Cookie()] = None, jw_session: Annotated[str | None, Cookie()] = None
    ) -> dict[str, Any]:
        if not helper.shows(jw_job) and not signed_in(jw_session):
            raise HTTPException(403, WAITING if helper.running() else "지금은 점검 중이 아닙니다.")
        return helper.status()

    def signed_in(session: str | None) -> bool:
        """관리자의 로그인인지. 앱이 멈춰 확인할 수 없으면 아닌 것으로 본다."""
        if not session or not seats.acquire(timeout=2):
            return False
        try:
            with open_once(settings) as conn:
                return permissions.is_admin(admin(conn, session))
        except (psycopg.Error, HTTPException):
            return False
        finally:
            seats.release()

    @app.get("/maintenance/version")
    def read_version(me: Admin) -> dict[str, Any]:
        """지금 버전과 새 버전의 바뀐 점."""
        if helper.running():
            raise HTTPException(409, "다른 작업이 진행 중입니다. 끝난 뒤 다시 시도해 주세요.")
        lines: list[str] = []
        found = runner.run(["check"], lines.append)
        commits = [line.split("\t", 2) for line in lines if line.count("\t") >= 2]
        now = next(({"date": day, "title": title} for kind, day, title in commits if kind == "now"), None)
        return {
            "current": now,
            "changes": [{"date": day, "title": title} for kind, day, title in commits if kind == "new"],
            "error": None if found else (lines[-1] if lines else "새 버전을 확인하지 못했습니다."),
        }

    @app.get("/maintenance/backups")
    def read_backups(me: Admin) -> dict[str, Any]:
        disk = shutil.disk_usage(settings.data_dir if settings.data_dir.exists() else BACKEND)
        space = {"free_gb": round(disk.free / 1e9), "total_gb": round(disk.total / 1e9)}
        try:
            made = backup.available(settings)
        except backup.BackupFailed as error:
            return {"backups": [], "error": str(error), **space}
        return {"backups": made, "error": None, **space}

    @app.post("/maintenance/jobs", status_code=202)
    def start(body: JobBody, me: Admin, conn: Db, response: Response) -> dict[str, Any]:
        confirm_password(conn, me, body.password)
        command: list[str] = [body.action]
        if body.when == "night":
            if body.action != "update":
                raise HTTPException(422, "업데이트만 예약할 수 있습니다.")
            helper.schedule()
            log_access(conn, me.id, "업데이트 예약")
            return helper.status()
        if body.action == "restore":
            if body.confirm.strip() != "복원":
                raise HTTPException(422, "'복원'을 입력해 주세요. 백업 이후의 기록은 사라집니다.")
            try:
                command.append(str(backup.find(settings, body.backup)))
            except backup.BackupFailed as error:
                raise HTTPException(422, str(error)) from None
        # 작업이 자료를 바꾸기 전에 누가 시작했는지 먼저 남긴다.
        log_access(conn, me.id, f"점검 시작 {body.action}", body.backup if body.action == "restore" else "")
        conn.commit()
        viewer = secrets.token_urlsafe(32)
        helper.start(command, viewer)
        response.set_cookie(
            VIEW_COOKIE, viewer, max_age=VIEW_S, path="/maintenance", httponly=True, samesite="strict", secure=settings.secure_cookies
        )
        return helper.status()

    @app.post("/maintenance/schedule/cancel")
    def cancel(me: Admin, conn: Db) -> dict[str, Any]:
        helper.cancel()
        log_access(conn, me.id, "업데이트 예약 취소")
        return helper.status()

    return app


@contextmanager
def open_once(settings: Settings) -> Iterator[Conn]:
    with psycopg.Connection[DictRow].connect(
        settings.database_url, row_factory=dict_row, connect_timeout=5, options="-c timezone=Asia/Seoul"
    ) as conn:
        yield conn


def tell_admins(settings: Settings, action: str, done: bool) -> None:
    """실패하면 관리자의 확인할 일에 남기고, 다음에 성공하면 지운다."""
    if action not in ("update", "backup", "restore"):
        return
    try:
        with open_once(settings) as conn:
            todos.keep(
                conn, not done, f"maintenance:{action}", "점검", f"{LABELS[action]} 작업을 마치지 못했습니다", "#/updates", "admin"
            )
    except psycopg.Error:
        log.exception("점검 결과를 확인할 일에 남기지 못했습니다.")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = settings_from_env()
    home = Path(os.environ["JW_HOME"])
    script = BACKEND.parent / "deploy" / "update.sh"
    runner = ScriptRunner(script, home / "logs" / "update.log")

    def finished(action: str, done: bool) -> None:
        tell_admins(settings, action, done)
        if action == "update" and done:
            # 새 버전의 도우미로 바꾼다. 종료하면 launchd가 다시 시작하고, 진행 상황은 파일에서 이어진다.
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(30)  # 종료되는 동안 새 작업을 받지 않는다.

    helper = Helper(home / "run" / "state.json", runner, lambda: datetime.now(KST), finished)

    def watch() -> None:
        helper.recover()
        while True:
            time.sleep(20)
            try:
                helper.tick()
            except Exception:
                log.exception("예약한 업데이트를 시작하지 못했습니다.")

    threading.Thread(target=watch, daemon=True).start()
    uvicorn.run(create_updater(settings, helper, runner), host="127.0.0.1", port=settings.updater_port, timeout_graceful_shutdown=5,
                server_header=False, forwarded_allow_ips="127.0.0.1")


PAGE = """<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>점검 진행 상황</title>
<meta name="robots" content="noindex, nofollow, noarchive"><link rel="stylesheet" href="/maintenance/page.css">
<main><h1 id="title" role="status">확인하고 있습니다</h1><ol id="steps"></ol><p id="message"></p><a id="home" href="/" hidden>앱 열기</a></main>
<script src="/maintenance/page.js"></script></html>"""

STYLE = """body{margin:0;min-height:100vh;display:grid;place-content:center;background:#f3faf2;color:#14351a;font:18px/1.6 system-ui;padding:24px}
main{width:min(32rem,calc(100vw - 48px));background:#fff;border-radius:24px;padding:32px;box-sizing:border-box}
h1{margin:0 0 12px;font-size:1.6rem}ol{padding-left:1.4rem}li:last-child{font-weight:700}
a{display:inline-block;margin-top:16px;padding:12px 24px;border-radius:99px;background:#1e7b34;color:#fff;text-decoration:none;font-weight:700}
a[hidden]{display:none}
"""

SCRIPT = """const at = (id) => document.getElementById(id);
const words = { running: "진행 중", done: "완료", failed: "확인 필요" };
async function show() {
  try {
    const answer = await fetch("/maintenance/status", { cache: "no-store" });
    const found = await answer.json();
    if (answer.ok) {
      const { job, scheduled_at } = found;
      at("title").textContent = job ? `${job.label} ${words[job.state]}` : "진행 중인 작업이 없습니다";
      at("steps").replaceChildren(...(job ? job.steps : []).map((step) => Object.assign(document.createElement("li"), { textContent: step.title })));
      at("message").textContent = (job && job.message) || (scheduled_at ? "예약한 업데이트가 있습니다." : "");
      at("home").hidden = Boolean(job && job.state === "running");
    } else {
      at("title").textContent = found.detail;
      at("steps").replaceChildren();
      at("message").textContent = "";
      at("home").hidden = false;
    }
  } catch {
    at("message").textContent = "연결을 기다리고 있습니다. 이 화면을 닫지 않아도 자동으로 이어집니다.";
  }
  setTimeout(show, 2000);
}
show();
"""


if __name__ == "__main__":
    main()
