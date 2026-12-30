"""외부 서비스 연결을 한곳에서 연다. 연결 키가 바뀌면 다음 요청부터 새 키로 다시 연결한다."""

from collections.abc import Callable
from dataclasses import replace
from typing import Any, Protocol

import httpx

from app import ai, alert_kinds, connections, preferences
from app.alerts import Sender, Solapi, open_sender
from app.config import AlertSettings, Church, Settings
from app.db import Conn
from app.kakao import Kakao, open_kakao
from app.sources import DocumentSource, PhotoSource, SourceError, open_event_drive, open_source


class LinkFailed(Exception):
    """연결 확인에 실패한 이유. 문구를 관리자에게 그대로 보여 준다."""


class Links(Protocol):
    """연결하지 않은 서비스는 None이다."""

    def photos(self, conn: Conn) -> PhotoSource | None: ...

    def events(self, conn: Conn) -> DocumentSource | None: ...

    def kakao(self, conn: Conn) -> Kakao | None: ...

    def ai(self, conn: Conn) -> ai.Model | None: ...

    def check(self, conn: Conn, service: str) -> None:
        """실제로 연결되는지 확인한다. 안 되면 LinkFailed."""


class LiveLinks:
    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        self._settings = settings
        self._http = http or httpx.Client(timeout=20)
        self._kept: dict[str, tuple[Settings, Any]] = {}

    def photos(self, conn: Conn) -> PhotoSource | None:
        return self._open("photos", connections.current(conn, self._settings), open_source)

    def events(self, conn: Conn) -> DocumentSource | None:
        return self._open("events", connections.current(conn, self._settings), open_event_drive)

    def kakao(self, conn: Conn) -> Kakao | None:
        return self._open("kakao", connections.current(conn, self._settings), open_kakao)

    def ai(self, conn: Conn) -> ai.Model | None:
        settings = connections.current(conn, self._settings)
        return self._open("ai", replace(settings, church=preferences.current(conn, settings.church)), ai.open_model)

    def sender(self, conn: Conn) -> Sender | None:
        settings = connections.current(conn, self._settings)
        church = preferences.current(conn, settings.church)
        return self._open("sender", replace(settings, church=replace(church, alerts=self.alerts(conn, church))), open_sender)

    def alerts(self, conn: Conn, church: Church) -> AlertSettings:
        """관리자가 직접 만든 알림의 승인 번호까지 더한 발송 설정."""
        return replace(church.alerts, templates=church.alerts.templates | alert_kinds.templates(conn))

    def check(self, conn: Conn, service: str) -> None:
        settings = connections.current(conn, self._settings)
        if not connections.ready(settings, service):
            raise LinkFailed("연결 키가 아직 없습니다. 키를 먼저 등록해 주세요.")
        if service == "google":
            source = self.photos(conn)
            assert source is not None
            try:
                source.list_folder(None)
                if documents := self.events(conn):
                    documents.children([documents.root_id])
            except SourceError as error:
                raise LinkFailed(f"{error}. 연결 키와 폴더 번호, 폴더 공유를 확인해 주세요.") from None
        elif service == "solapi":
            self._get(Solapi.BALANCE, Solapi.sign(settings.solapi_key, settings.solapi_secret))
        elif service == "gemini":
            # https://ai.google.dev/gemini-api/docs/api-key
            self._get("https://generativelanguage.googleapis.com/v1beta/models", {"x-goog-api-key": settings.gemini_key})
        elif service == "kakao_share":
            raise LinkFailed("신청 화면의 '단톡방 공유'를 눌러 확인해 주세요.")
        else:
            raise LinkFailed("카카오는 '내 설정'의 카카오 연결을 눌러 확인해 주세요.")

    def _get(self, url: str, headers: dict[str, str]) -> None:
        try:
            response = self._http.get(url, headers=headers)
        except httpx.HTTPError:
            raise LinkFailed("연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from None
        if response.status_code in (400, 401, 403):
            raise LinkFailed("연결 키가 맞지 않습니다. 다시 확인해 주세요.")
        if response.is_error:
            raise LinkFailed(f"서비스가 오류로 응답했습니다({response.status_code}). 잠시 후 다시 시도해 주세요.")

    def _open[T](self, name: str, settings: Settings, opener: Callable[[Settings], T]) -> T:
        kept = self._kept.get(name)
        if kept is None or kept[0] != settings:
            kept = self._kept[name] = (settings, opener(settings))
        opened: T = kept[1]
        return opened


def ai_desk(links: Links, conn: Conn, church: Church, teacher_id: int | None) -> ai.Desk:
    return ai.Desk(conn, links.ai(conn), church.ai, teacher_id)
