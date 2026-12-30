"""ProPresenter의 공식 네트워크 API 가운데 읽기와 재생 목록 만들기만 쓴다.

주소와 필드는 ProPresenter 7.9의 OpenAPI 문서를 따른다. 프로그램의 설정 > Network에 있는 'API Documentation' 버튼에서 볼 수 있다.
이 API에는 화면을 넘기는 주소와 지우는 주소도 있다. 실수로도 부를 수 없도록 ALLOWED에 적은 주소만 허용한다.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote

from connection import Failed, call

_ID = r"[0-9A-Za-z-]+"
ALLOWED = tuple(
    (method, re.compile(path))
    for method, path in (
        ("GET", "/version"),
        ("GET", "/v1/libraries"),
        ("GET", f"/v1/library/{_ID}"),
        ("GET", f"/v1/presentation/{_ID}"),
        ("GET", "/v1/playlists"),
        ("GET", f"/v1/playlist/{_ID}"),
        ("POST", "/v1/playlists"),
        ("PUT", f"/v1/playlist/{_ID}"),
    )
)
MAX_SAME_NAMES = 20


def tidy(text: str) -> str:
    return unicodedata.normalize("NFC", text)


@dataclass(frozen=True)
class Title:
    uuid: str
    title: str
    library: str


class Presenter(Protocol):
    """자막 프로그램. 다른 프로그램을 쓰는 교회는 이 다섯 가지를 구현해 바꿀 수 있다."""

    def version(self) -> str: ...

    def titles(self) -> list[Title]: ...

    def current_playlist(self) -> dict[str, Any] | None:
        """{"name": 이름, "items": [제목]}. 재생 중인 목록이 없으면 None."""

    def slides(self, uuid: str) -> list[str]: ...

    def make_playlist(self, name: str, items: list[dict[str, Any]]) -> str:
        """만든 재생 목록의 이름. 이미 있는 다른 목록은 고치지 않는다."""


class ProPresenter:
    def __init__(self, url: str) -> None:
        self._url = url.rstrip("/")

    def _ask(self, method: str, path: str, body: Any = None) -> Any:
        if not any(method == allowed and pattern.fullmatch(path) for allowed, pattern in ALLOWED):
            raise Failed(f"허용하지 않은 요청입니다: {method} {path}")
        return call(method, self._url + path, body)

    def version(self) -> str:
        return str(self._ask("GET", "/version")["host_description"])

    def titles(self) -> list[Title]:
        found = []
        for library in self._ask("GET", "/v1/libraries"):
            # 7.9 문서는 {"id": {...}} 모양이다. 다른 판이 id 없이 보내도 읽는다.
            entry = library.get("id", library)
            for item in self._ask("GET", f"/v1/library/{quote(entry['uuid'], safe='')}")["items"]:
                found.append(Title(item["uuid"], tidy(item["name"]), tidy(entry["name"])))
        return found

    def current_playlist(self) -> dict[str, Any] | None:
        try:
            # 새 판의 주소. 자막과 광고가 따로 들어 있다.
            active = (self._ask("GET", "/v1/playlist/active") or {}).get("presentation") or {}
            playlist = active.get("playlist")
        except Failed as failure:
            if failure.status != 404:
                raise
            playlist = self._current()
        if not playlist or not playlist.get("uuid"):
            return None
        return {"name": tidy(playlist["name"]), "items": self._items(playlist["uuid"])}

    def _current(self) -> Any:
        """7.9의 주소. 재생 중인 목록이 없을 때의 응답은 문서에 없어 404도 '없음'으로 본다."""
        try:
            return self._ask("GET", "/v1/playlist/current")
        except Failed as failure:
            if failure.status != 404:
                raise
            return None

    def _items(self, uuid: str) -> list[str]:
        return [tidy(item["id"]["name"]) for item in self._ask("GET", f"/v1/playlist/{quote(uuid, safe='')}")["items"]]

    def slides(self, uuid: str) -> list[str]:
        found = self._ask("GET", f"/v1/presentation/{quote(uuid, safe='')}")
        found = found.get("presentation", found)
        return [slide["text"] for group in found["groups"] for slide in group["slides"] if slide.get("enabled", True)]

    def make_playlist(self, name: str, items: list[dict[str, Any]]) -> str:
        wanted = [tidy(item["title"]) for item in items]
        known = self._playlists(self._ask("GET", "/v1/playlists"))
        for number in range(1, MAX_SAME_NAMES + 1):
            title = name if number == 1 else f"{name} ({number})"
            uuid = known.get(title)
            if uuid is None:
                made = self._ask("POST", "/v1/playlists", {"name": title, "type": "playlist"})
                uuid = made["id"]["uuid"]
            else:
                there = self._items(uuid)
                if there == wanted:
                    return title
                if there:
                    continue  # 방송반이 고친 목록일 수 있으므로 건드리지 않고 새 이름으로 만든다.
            self._ask(
                "PUT",
                f"/v1/playlist/{quote(uuid, safe='')}",
                [
                    {
                        "id": {"uuid": item["uuid"] or "", "name": item["title"], "index": index},
                        "type": "presentation" if item["uuid"] else "header",
                        "is_hidden": False,
                        "is_pco": False,
                    }
                    for index, item in enumerate(items)
                ],
            )
            if self._items(uuid) != wanted:
                raise Failed("재생 목록을 만들었지만 순서가 다릅니다. ProPresenter에서 확인해 주세요.")
            return title
        raise Failed("같은 이름의 재생 목록이 너무 많습니다.")

    def _playlists(self, entries: list[Any]) -> dict[str, str]:
        found: dict[str, str] = {}
        for entry in entries:
            if entry.get("type") == "group":
                found.update(self._playlists(entry.get("playlists") or []))
            else:
                found.setdefault(tidy(entry["id"]["name"]), entry["id"]["uuid"])
        return found
