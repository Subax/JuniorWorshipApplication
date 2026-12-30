"""외부 서비스의 연결 키. 화면에서 저장한 값이 비밀 설정 파일(settings.env)보다 우선한다."""

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from google.oauth2 import service_account

from app.config import Church, Settings
from app.db import Conn
from app.forms import BadValue

SERVICES: dict[str, tuple[str, ...]] = {
    "kakao": ("kakao_key", "kakao_secret"),
    "kakao_share": ("kakao_js_key",),
    "solapi": ("solapi_key", "solapi_secret"),
    "google": ("google_key_json", "google_folder_id", "google_event_folder_id"),
    "gemini": ("gemini_key",),
}
"""서비스마다 저장하는 값. 이름은 Settings의 항목과 같다."""
OPTIONAL = {"google_event_folder_id"}
MAX_LENGTH = 10_000


@dataclass(frozen=True)
class _Saved:
    value: str | None
    """암호화 키가 바뀌어 읽을 수 없으면 None."""
    tail: str


def _cipher(settings: Settings) -> Fernet:
    if settings.secrets_key:
        return Fernet(settings.secrets_key)
    # 얼굴 키를 그대로 쓰지 않고, 거기서 용도가 다른 키를 만든다.
    source = base64.urlsafe_b64decode(settings.face_key)
    made = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"juniorworship connection keys").derive(source)
    return Fernet(base64.urlsafe_b64encode(made))


def _read(conn: Conn, settings: Settings) -> dict[str, _Saved]:
    cipher = _cipher(settings)

    def opened(sealed: bytes) -> str | None:
        try:
            return cipher.decrypt(sealed).decode()
        except InvalidToken:
            return None

    rows = conn.execute("select name, sealed, tail from connection_keys").fetchall()
    return {row["name"]: _Saved(opened(row["sealed"]), row["tail"]) for row in rows}


def current(conn: Conn, settings: Settings) -> Settings:
    """화면에서 저장한 키를 반영한 설정."""
    saved = {name: each.value for name, each in _read(conn, settings).items() if each.value is not None}
    changed = replace(settings, **saved)  # type: ignore[arg-type]
    if settings.photo_source == "off" and changed.google_key_json and changed.google_folder_id:
        return replace(changed, photo_source="google")
    return changed


def ready(settings: Settings, service: str) -> bool:
    if service == "google":
        return settings.photo_source != "off"
    return all(getattr(settings, name) for name in SERVICES[service])


def sends_alerts(conn: Conn, settings: Settings, church: Church) -> bool:
    """알림톡을 보낼 준비가 되었는지. alerts.open_sender와 같은 조건이다."""
    return ready(current(conn, settings), "solapi") and bool(church.alerts.channel_id)


def overview(conn: Conn, settings: Settings) -> dict[str, dict[str, Any]]:
    """화면에 보낼 상태. 키는 끝 네 자리만 보낸다."""
    saved = _read(conn, settings)
    now = current(conn, settings)

    def field(name: str) -> dict[str, Any]:
        if name in saved:
            return {"source": "screen", "tail": saved[name].tail, "readable": saved[name].value is not None}
        value = getattr(settings, name)
        if name == "google_key_json" and settings.photo_source == "google" and settings.google_key_file:
            return {"source": "file", "tail": "", "readable": True}
        return {"source": "file" if value else None, "tail": _tail(name, value), "readable": True}

    return {
        service: {"ready": ready(now, service), "fields": {name: field(name) for name in names}}
        for service, names in SERVICES.items()
    }


def save(conn: Conn, settings: Settings, service: str, values: Mapping[str, str]) -> None:
    """보낸 값만 바꾼다. 화면은 저장된 키를 다시 받지 못하므로 빈 값은 '그대로 두기'다."""
    given = {name: value.strip() for name, value in values.items() if value.strip()}
    if not given or set(given) - set(SERVICES[service]):
        raise BadValue("저장할 연결 키를 입력해 주세요.")
    if any(len(value) > MAX_LENGTH for value in given.values()):
        raise BadValue("연결 키가 너무 깁니다. 복사한 내용을 다시 확인해 주세요.")
    if "google_key_json" in given:
        _check_google_key(given["google_key_json"])
    cipher = _cipher(settings)
    for name, value in given.items():
        conn.execute(
            """insert into connection_keys (name, sealed, tail) values (%s, %s, %s)
               on conflict (name) do update set sealed = excluded.sealed, tail = excluded.tail, saved_at = now()""",
            (name, cipher.encrypt(value.encode()), _tail(name, value)),
        )
    missing = [name for name in SERVICES[service] if name not in OPTIONAL and not getattr(current(conn, settings), name)]
    if missing and not (service == "google" and settings.google_key_file):
        raise BadValue("연결에 필요한 내용이 빠져 있습니다. 모든 칸을 입력해 주세요.")


def remove(conn: Conn, service: str) -> None:
    conn.execute("delete from connection_keys where name = any(%s)", (list(SERVICES[service]),))


def _tail(name: str, value: str) -> str:
    """끝 네 자리. 짧은 값은 네 자리로도 짐작할 수 있으므로 보여 주지 않는다."""
    if name == "google_key_json":
        value = str(json.loads(value).get("private_key_id", "")) if value else ""
    return value[-4:] if len(value) >= 12 else ""


def _check_google_key(text: str) -> None:
    try:
        service_account.Credentials.from_service_account_info(json.loads(text))  # type: ignore[no-untyped-call]
    except (ValueError, TypeError, AttributeError):
        raise BadValue("구글 서비스 계정의 키 파일(.json)을 선택해 주세요.") from None
