"""음향 콘솔 연결부. 채널 볼륨을 읽고 쓰는 일만 있다.

Mixing Station 데스크톱판의 OSC 주소를 쓴다. 주소의 모양은 공식 문서를 따른다.
https://mixingstation.app/ms-docs/integrations/apis (읽기 /con/v/ch.0.mix.lvl, 쓰기 /con/v/ch.0.mix.lvl f -5)
문서에 없는 것: 응답의 주소 모양과 OSC 기본 포트. 응답은 요청과 같은 주소로 온다고 보았고, 다르면 '응답 없음'이 되어 아무것도 바꾸지 않는다.
"""

from __future__ import annotations

import math
import re
import socket
import struct
import time
from typing import Protocol

from connection import Failed

ALLOWED = re.compile(r"/con/v/ch\.\d{1,3}\.mix\.lvl")
"""채널 볼륨 하나뿐이다. 전체 볼륨, 마이크 전원(mix.on), 스피커 설정의 주소는 이 모양에 맞지 않아 보낼 수 없다."""
LOWEST = -150.0


class Console(Protocol):
    """음향 콘솔. 다른 콘솔을 쓰는 교회는 이것을 구현해 바꿀 수 있다. 채널 번호는 1부터 센다."""

    name: str
    checked: bool
    """실제 콘솔에서 동작을 확인했는지."""

    def faders(self, numbers: list[int]) -> dict[int, float]:
        """채널 볼륨(dB). 하나라도 읽지 못하면 Failed."""

    def levels(self, numbers: list[int]) -> dict[int, float]:
        """지금 소리 크기(dB). 읽을 수 없는 콘솔이면 빈 dict."""

    def set_fader(self, number: int, db: float) -> None: ...


class MixingStation:
    name, checked = "Mixing Station", False

    def __init__(self, address: str, timeout: float = 1.0) -> None:
        host, _, port = address.rpartition(":")
        if not host or not port.isdigit():
            raise Failed("콘솔 주소는 127.0.0.1:9000 형식으로 적어 주세요.")
        self._timeout = timeout
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self._socket.connect((host, int(port)))
        except (OSError, OverflowError) as error:
            self._socket.close()
            raise Failed(f"콘솔 주소를 확인해 주세요: {error}") from None

    def faders(self, numbers: list[int]) -> dict[int, float]:
        wanted = {_path(number): number for number in numbers}
        found: dict[int, float] = {}
        try:
            self._empty()
            for path in wanted:
                self._send(path)
            until = time.monotonic() + self._timeout
            while len(found) < len(wanted):
                left = until - time.monotonic()
                if left <= 0:
                    raise Failed("음향 콘솔 프로그램이 응답하지 않습니다.")
                self._socket.settimeout(left)
                path, value = decode(self._socket.recv(65536))
                if path in wanted and value is not None:
                    found[wanted[path]] = max(value, LOWEST)
        except OSError:
            raise Failed("음향 콘솔 프로그램이 응답하지 않습니다.") from None
        return found

    def levels(self, numbers: list[int]) -> dict[int, float]:
        """소리 크기는 웹소켓으로만 제공되고 채널을 고르는 값이 문서에 없어 읽지 않는다. 앱에서 사람이 입력한다."""
        return {}

    def set_fader(self, number: int, db: float) -> None:
        try:
            self._send(_path(number), db)
        except OSError:
            raise Failed("음향 콘솔 프로그램에 연결하지 못했습니다.") from None

    def _send(self, path: str, value: float | None = None) -> None:
        if not ALLOWED.fullmatch(path):
            raise Failed(f"허용하지 않은 주소입니다: {path}")
        self._socket.settimeout(self._timeout)
        self._socket.send(encode(path, value))

    def _empty(self) -> None:
        """늦게 도착한 이전 응답을 버린다."""
        self._socket.settimeout(0)
        try:
            while True:
                self._socket.recv(65536)
        except OSError:
            pass


def _path(number: int) -> str:
    """콘솔의 1번 채널이 ch.0이다."""
    return f"/con/v/ch.{number - 1}.mix.lvl"


def _text(text: str) -> bytes:
    data = text.encode() + b"\0"
    return data + b"\0" * (-len(data) % 4)


def encode(path: str, value: float | None = None) -> bytes:
    """OSC 1.0 메시지. 값이 없으면 읽기 요청이다."""
    return _text(path) + (_text(",") if value is None else _text(",f") + struct.pack(">f", value))


def decode(data: bytes) -> tuple[str, float | None]:
    """주소와 첫 번째 값. 숫자 하나가 아니면 값은 None."""
    try:
        path, rest = _read(data)
        kinds, rest = _read(rest)
        if kinds in (",f", ",d"):
            value = float(struct.unpack(">f" if kinds == ",f" else ">d", rest[: 4 if kinds == ",f" else 8])[0])
            return path, None if math.isnan(value) else value
    except (ValueError, struct.error):
        return "", None
    return path, None


def _read(data: bytes) -> tuple[str, bytes]:
    end = data.index(b"\0")
    return data[:end].decode("ascii"), data[end + 4 - end % 4 :]
