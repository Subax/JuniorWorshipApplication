"""음향 도우미의 방송실 쪽. 볼륨을 읽어 앱에 알리고, 앱에서 사람이 승인한 조절 하나를 적용한다.

python3 sound.py connect   콘솔 프로그램의 주소 등록. 비워 두면 연결을 끈다 (처음에는 꺼져 있음)
python3 sound.py run       계속 실행

실제 콘솔로 확인하지 않음. 예배가 없는 날 먼저 시험한다.
서버가 확인한 안전 규칙을 여기에서 한 번 더 확인한다: 한 번에 1dB, 처음 볼륨에서 위아래 3dB, 손으로 만진 채널 중지.
"""

from __future__ import annotations

import sys
import time
from dataclasses import replace
from typing import Any, Callable

import connection
from connection import Failed, Server
from console import Console, MixingStation

STEP_DB, SPAN_DB = 1.0, 3.0
TOUCH_DB, MISS_DB, EPS = 0.1, 0.5, 0.01
LATE_SECONDS = 3.0
"""서버의 답이 이보다 늦게 오면 그 안의 조절은 적용하지 않는다."""
SETTLE_SECONDS = 0.2
EVERY_SECONDS = 1.0


class SoundHelper:
    def __init__(
        self, server: Server, console: Console, clock: Callable[[], float] = time.monotonic, wait: Callable[[float], None] = time.sleep
    ) -> None:
        self._server, self._console, self._clock, self._wait = server, console, clock, wait
        self._numbers: list[int] = []
        self._service: str | None = None
        self._last: dict[int, float] = {}
        self._base: dict[int, float] = {}
        self._stopped: set[int] = set()
        self._done: list[dict[str, Any]] = []
        """서버에 아직 알리지 못한 결과."""

    def run_once(self) -> str:
        status: dict[str, Any] = {"console": self._console.name, "checked": self._console.checked, "done": self._done}
        try:
            faders = self._console.faders(self._numbers) if self._numbers else {}
            levels = self._console.levels(self._numbers) if self._numbers else {}
        except Failed as failure:
            # 콘솔은 현재 값을 유지한다. 끊긴 사이의 승인은 서버가 버린다.
            self._ask({**status, "connected": False, "problem": str(failure)[:300]})
            return str(failure)
        touched = sorted(number for number, db in faders.items() if abs(db - self._last.get(number, db)) > TOUCH_DB)
        self._last.update(faders)
        self._stopped.update(touched)
        started = self._clock()
        answer = self._ask(
            {
                **status, "connected": True, "touched": touched,
                "faders": [{"number": number, "fader_db": db, "level_db": levels.get(number)} for number, db in faders.items()],
            }
        )
        self._numbers = answer["channels"]
        if answer["service"] != self._service:
            self._service, self._stopped = answer["service"], set()
            self._base = dict(faders)
        move = answer["move"]
        if move is None:
            return "예배 중. 승인한 조절이 없습니다." if self._service else "콘솔에 연결됨. 볼륨 조절 제안을 시작하기 전입니다."
        late = self._clock() - started > LATE_SECONDS
        result = {"problem": "승인이 늦게 도착해 적용하지 않음"} if late else self._apply(move)
        self._done.append({"id": move["id"], **result})
        return result.get("problem") or f"{move['number']}번 채널을 {result['fader_db']:.1f}dB로 조절했습니다."

    def _ask(self, status: dict[str, Any]) -> Any:
        sent = len(status["done"])
        answer = self._server.ask("POST", "/sound", status)
        del self._done[:sent]
        return answer

    def _apply(self, move: dict[str, Any]) -> dict[str, Any]:
        """거절하거나 결과가 이상하면 problem을 돌려준다. 다시 시도하지 않는다."""
        number, start, target = move["number"], move["from_db"], move["to_db"]
        if number in self._stopped:
            return {"problem": "콘솔에서 직접 조절"}
        if number not in self._base or number not in self._last:
            return {"problem": "처음 볼륨을 읽지 못한 채널"}
        if not abs(target - start) <= STEP_DB + EPS:
            return {"problem": "한 번에 1dB를 넘는 조절"}
        if not all(abs(target - base) <= SPAN_DB + TOUCH_DB for base in (self._base[number], move["base_db"])):
            return {"problem": "예배 전체의 3dB를 넘는 조절"}
        try:
            [now] = self._console.faders([number]).values()
            if abs(now - self._last[number]) > TOUCH_DB or abs(now - start) > TOUCH_DB:
                self._stopped.add(number)
                return {"problem": "콘솔에서 직접 조절"}
            self._console.set_fader(number, target)
            self._wait(SETTLE_SECONDS)
            [after] = self._console.faders([number]).values()
        except Failed as failure:
            self._stopped.add(number)
            return {"problem": f"조절 결과를 알 수 없음: {failure}"[:300]}
        self._last[number] = after
        if abs(after - target) > MISS_DB:
            self._stopped.add(number)
            return {"problem": "적용한 볼륨이 승인한 볼륨과 다름"}
        return {"fader_db": after}


def connect() -> None:
    config = connection.load()
    print("Mixing Station의 앱 전체 설정에서 OSC를 켜고 포트 번호를 확인해 주세요. 실제 콘솔로 확인하지 않은 기능입니다.")
    address = input("콘솔 프로그램 주소 (예: 127.0.0.1:9000, 비워 두면 끄기): ").strip()
    if address:
        MixingStation(address)
    connection.save(replace(config, console=address))
    print("저장했습니다. 이제 이 폴더의 start-sound.command 파일을 두 번 눌러 시작해 주세요." if address else "음향 콘솔 연결을 껐습니다.")


def run() -> None:
    config = connection.load()
    if not config.console:
        raise Failed("음향 콘솔 연결이 꺼져 있습니다. 먼저 python3 sound.py connect 를 실행해 주세요.")
    helper, last = SoundHelper(Server(config.server, config.token), MixingStation(config.console)), ""
    while True:
        try:
            message = helper.run_once()
        except Failed as failure:
            message = f"교회 앱: {failure}"
        except Exception as error:  # 예상하지 못한 응답에도 멈추지 않는다. 조절은 다음 승인 때만 한다.
            message = f"예상하지 못한 오류: {error!r}"
        if message != last:
            print(time.strftime("%m-%d %H:%M"), message, flush=True)
            last = message
        time.sleep(EVERY_SECONDS)


if __name__ == "__main__":
    commands = {"connect": connect, "run": run}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    try:
        commands[sys.argv[1]]()
    except Failed as failure:
        raise SystemExit(str(failure)) from None
    except KeyboardInterrupt:
        pass
