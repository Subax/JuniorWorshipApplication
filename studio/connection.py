"""도우미의 설정 파일과 업무 서버 연결. 맥에 있는 파이썬만으로 실행되도록 표준 라이브러리만 쓴다."""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

CONFIG = Path.home() / ".juniorworship-studio.json"
TIMEOUT = 20


class Failed(Exception):
    """사람에게 그대로 보여 줄 수 있는 오류."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Config:
    server: str
    """업무 서버 주소. 예: https://app.example.kr"""
    token: str
    propresenter: str
    """ProPresenter의 네트워크 주소. 예: http://127.0.0.1:1025"""
    folder: str
    """확인 완료한 글 파일을 저장할 폴더."""
    console: str = ""
    """음향 콘솔 프로그램의 주소. 비어 있으면 음향 연결을 끈 것이다."""


def load(path: Path = CONFIG) -> Config:
    try:
        return Config(**json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        raise Failed("먼저 python3 helper.py register 를 실행해 주세요.") from None


def save(config: Config, path: Path = CONFIG) -> None:
    """토큰이 들어 있으므로 처음부터 본인만 읽을 수 있는 파일로 만든다."""
    path.unlink(missing_ok=True)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(asdict(config), file, ensure_ascii=False, indent=2)


AGENT = "Mozilla/5.0 (Macintosh) JuniorWorshipStudio/1.0"
"""서버 앞의 Cloudflare는 파이썬의 기본 이름을 로봇으로 보고 막을 수 있다."""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: Any) -> None:
        return None


def call(method: str, url: str, body: Any = None, token: str = "") -> Any:
    """JSON으로 묻고 답을 받는다. 답이 비어 있으면 None."""
    request = urllib.request.Request(url, method=method, headers={"User-Agent": AGENT})
    if body is not None:
        request.data = json.dumps(body, ensure_ascii=False).encode()
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", "Bearer " + token)
    # 다른 주소로 보내는 답을 따라가면 토큰도 그 주소로 간다. 맥에 설정한 프록시도 거치지 않는다.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay)
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            text = response.read().decode()
    except urllib.error.HTTPError as error:
        raise Failed(_reason(error), error.code) from None
    except OSError as error:
        raise Failed(f"연결하지 못했습니다: {error}") from None
    try:
        return json.loads(text) if text.strip() else None
    except ValueError:
        raise Failed("알 수 없는 응답을 받았습니다.") from None


def quoted(text: str) -> str:
    return quote(text, safe="")


def _reason(error: urllib.error.HTTPError) -> str:
    try:
        detail = json.loads(error.read())["detail"]
    except (ValueError, KeyError, TypeError):
        detail = None
    return detail if isinstance(detail, str) else f"오류 응답을 받았습니다({error.code})."


def _private(url: str) -> bool:
    """토큰을 보내도 되는 주소인지. http는 같은 와이파이의 개발 서버에만 쓴다."""
    parts = urlsplit(url)
    name = parts.hostname or ""
    if parts.scheme != "http":
        return parts.scheme == "https" and bool(name)
    try:
        return ipaddress.ip_address(name).is_private
    except ValueError:
        return "." not in name or name.endswith(".local")


class Server:
    """업무 서버의 도우미 전용 주소."""

    def __init__(self, url: str, token: str = "") -> None:
        if not _private(url):
            raise Failed("업무 서버 주소는 https://로 시작해야 합니다.")
        self._url, self._token = url.rstrip("/"), token

    def ask(self, method: str, path: str, body: Any = None) -> Any:
        return call(method, f"{self._url}/api/studio{path}", body, self._token)
