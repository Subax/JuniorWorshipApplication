"""방송실 도우미. 방송실 맥에서 실행한다.

python3 helper.py register   등록 번호로 업무 서버에 연결 (처음 한 번)
python3 helper.py run        계속 실행하며 자막을 전달하고 검사

도우미가 업무 서버로 먼저 접속하므로 방송실 맥의 방화벽을 열 필요가 없다.
화면을 넘기거나 자막을 지우는 기능은 없다.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import connection
from connection import Config, Failed, Server
from propresenter import Presenter, ProPresenter, Title

EVERY_SECONDS = 30


class Helper:
    def __init__(self, server: Server, presenter: Presenter, folder: Path) -> None:
        self._server, self._presenter, self._folder = server, presenter, folder
        self._sent: list[Title] | None = None

    def run_once(self) -> str:
        """일감 하나를 처리하고 상황을 한 줄로 돌려준다."""
        work = self._server.ask("GET", "/work")
        if work["paused_until"]:
            return f"예배 시간입니다. {work['paused_until'][11:16]}까지 쉽니다."
        try:
            titles = self._report()
        except Failed as failure:
            self._server.ask("PUT", "/status", {"problem": f"ProPresenter: {failure}"[:300]})
            return f"ProPresenter에 연결하지 못했습니다. {failure}"
        if work["delivery"] is None:
            return "전달할 자막이 없습니다."
        try:
            return self._deliver(work["delivery"], titles)
        except (Failed, OSError) as failure:
            self._server.ask("PUT", "/status", {"problem": str(failure)[:300]})
            return str(failure)

    def _report(self) -> list[Title]:
        version, titles = self._presenter.version(), self._presenter.titles()
        status = {"propresenter": version, "playlist": self._presenter.current_playlist()}
        # 보관함은 바뀌었을 때만 보낸다.
        changed = titles != self._sent
        self._server.ask("PUT", "/status", {**status, "library": [asdict(title) for title in titles] if changed else None})
        self._sent = titles
        return titles

    def _deliver(self, delivery: dict[str, Any], titles: list[Title]) -> str:
        for file in delivery["files"]:
            self._save(file["name"], file["text"])
        wanted = {name for file in delivery["files"] for name in (file["title"], file["name"])}
        found = [
            {"title": title.title, "uuid": title.uuid, "slides": self._presenter.slides(title.uuid)}
            for title in titles
            if title.title in wanted
        ]
        path = f"/work/{delivery['held_on']}/{delivery['revision']}"
        answer = self._server.ask("POST", f"{path}/found", {"presentations": found})
        if answer["waiting"]:
            return f"ProPresenter에서 글 파일을 가져와 주세요: {', '.join(answer['waiting'])}"
        if not answer["same"]:
            return f"원고와 글자가 다릅니다. 앱에서 다른 곳을 확인해 주세요: {', '.join(answer['different'])}"
        playlist = answer["playlist"]
        try:
            made = {"name": self._presenter.make_playlist(playlist["name"], playlist["items"])}
        except Failed as failure:
            # 자막은 이미 확인됐으므로 재생 목록만 사람에게 맡긴다.
            made = {"problem": str(failure)[:300]}
        self._server.ask("POST", f"{path}/playlist", made)
        return "방송 준비 완료" + (". 재생 목록은 직접 만들어 주세요." if "problem" in made else "")

    def _save(self, name: str, text: str) -> None:
        if Path(name).name != name or name.startswith("."):
            raise Failed(f"저장할 수 없는 파일 이름입니다: {name}")
        self._folder.mkdir(parents=True, exist_ok=True)
        target, body = self._folder / name, text.encode("utf-8")
        if target.exists():
            if target.read_bytes() != body:
                raise Failed(f"같은 이름의 다른 파일이 있어 저장하지 않았습니다. 파일을 옮겨 주세요: {name}")
            return
        partial = target.with_name(f".{name}.part")
        partial.write_bytes(body)
        os.replace(partial, target)


def register() -> None:
    server = input("업무 서버 주소 (예: https://app.example.kr): ").strip()
    code = input("등록 번호 8자리: ").strip()
    port = input("ProPresenter의 설정 > Network에 보이는 포트 번호: ").strip()
    folder = input("글 파일을 저장할 폴더 (비워 두면 문서/주니어워십 자막): ").strip() or "~/Documents/주니어워십 자막"
    token = Server(server).ask("POST", "/register", {"code": code})["token"]
    connection.save(Config(server, token, f"http://127.0.0.1:{port}", str(Path(folder).expanduser())))
    print("연결했습니다. 이제 이 폴더의 start.command 파일을 두 번 눌러 시작해 주세요.")


def run() -> None:
    config = connection.load()
    helper = Helper(Server(config.server, config.token), ProPresenter(config.propresenter), Path(config.folder))
    last = ""
    while True:
        try:
            message = helper.run_once()
        except Failed as failure:
            message = f"업무 서버: {failure}"
        except Exception as error:  # 예상하지 못한 응답에도 멈추지 않고 다음 주기에 다시 한다.
            message = f"예상하지 못한 오류: {error!r}"
        if message != last:
            print(time.strftime("%m-%d %H:%M"), message, flush=True)
            last = message
        time.sleep(EVERY_SECONDS)


if __name__ == "__main__":
    commands = {"register": register, "run": run}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    try:
        commands[sys.argv[1]]()
    except Failed as failure:
        raise SystemExit(str(failure)) from None
    except KeyboardInterrupt:
        pass
