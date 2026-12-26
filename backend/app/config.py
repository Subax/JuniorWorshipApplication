"""교회 설정(church.toml)과 비밀 설정(환경 변수)."""

import os
import tomllib
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Literal, cast

from app.textbook import Week, load_textbook

BACKEND = Path(__file__).resolve().parent.parent

PhotoSource = Literal["off", "google", "demo"]
FaceEngineKind = Literal["off", "opencv", "demo"]


@dataclass(frozen=True)
class Theme:
    main: str
    ink: str
    button: str
    paper: str


@dataclass(frozen=True)
class FaceThresholds:
    auto: float
    ask: float
    margin: float
    template_days: int
    near: float = 0.12
    """태블릿 인증에 필요한 얼굴 너비. 화면 너비에 대한 비율."""


@dataclass(frozen=True)
class AlertSettings:
    channel_id: str
    sender_phone: str
    hour: int
    templates: dict[str, str]


@dataclass(frozen=True)
class Church:
    name: str
    ministry: str
    theme: Theme
    mottos: dict[int, str]
    grades: range
    worship_starts_at: time
    faces: FaceThresholds
    alerts: AlertSettings
    welcome: list[Week]
    view_px: int
    thumb_px: int
    sync_minutes: int


def _textbook_file(church_file: Path) -> Path:
    """교회 설정 옆에 교회만의 교재가 있으면 그것을, 없으면 기본 교재를 쓴다."""
    own = church_file.with_name("textbook.toml")
    return own if own.exists() else BACKEND / "textbook.toml"


def load_church(path: Path) -> Church:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return Church(
        name=raw["church"]["name"],
        ministry=raw["church"]["ministry"],
        theme=Theme(**raw["theme"]),
        mottos={int(year): text for year, text in raw["motto"].items()},
        grades=range(raw["grades"]["min"], raw["grades"]["max"] + 1),
        worship_starts_at=raw["worship"]["starts_at"],
        faces=FaceThresholds(**raw["faces"]),
        alerts=AlertSettings(**raw["alerts"]),
        welcome=load_textbook(_textbook_file(path), raw["church"]["name"], raw["church"]["ministry"]),
        view_px=raw["photos"]["view_px"],
        thumb_px=raw["photos"]["thumb_px"],
        sync_minutes=raw["photos"]["sync_minutes"],
    )


@dataclass(frozen=True)
class Settings:
    database_url: str
    data_dir: Path
    face_key: str
    church: Church
    photo_source: PhotoSource = "off"
    face_engine: FaceEngineKind = "off"
    model_dir: Path = BACKEND / "models"
    google_key_file: Path | None = None
    google_folder_id: str = ""
    demo_drive_dir: Path = BACKEND / "data" / "demo-drive"
    secure_cookies: bool = True
    google_event_folder_id: str = ""
    public_url: str = ""
    solapi_key: str = ""
    solapi_secret: str = ""
    backup_dir: Path | None = None
    app_url: str = ""
    kakao_key: str = ""
    kakao_secret: str = ""


def _choice(name: str, allowed: tuple[str, ...]) -> str:
    value = os.environ.get(name, "off")
    if value not in allowed:
        raise ValueError(f"{name}의 값은 {', '.join(allowed)} 중 하나여야 합니다: {value}")
    return value


def settings_from_env() -> Settings:
    env = os.environ
    photo_source = cast(PhotoSource, _choice("PHOTO_SOURCE", ("off", "google", "demo")))
    key_file = env.get("GOOGLE_KEY_FILE")
    if photo_source == "google" and not (key_file and env.get("GOOGLE_FOLDER_ID")):
        raise ValueError("구글 드라이브 연결에는 GOOGLE_KEY_FILE과 GOOGLE_FOLDER_ID가 필요합니다")
    return Settings(
        database_url=env["DATABASE_URL"],
        data_dir=Path(env.get("DATA_DIR", BACKEND / "data")),
        face_key=env["FACE_KEY"],
        church=load_church(Path(env.get("CHURCH_FILE", BACKEND / "church.toml"))),
        photo_source=photo_source,
        face_engine=cast(FaceEngineKind, _choice("FACE_ENGINE", ("off", "opencv", "demo"))),
        model_dir=Path(env.get("MODEL_DIR", BACKEND / "models")),
        google_key_file=Path(key_file) if key_file else None,
        google_folder_id=env.get("GOOGLE_FOLDER_ID", ""),
        demo_drive_dir=Path(env.get("DEMO_DRIVE_DIR", BACKEND / "data" / "demo-drive")),
        secure_cookies=env.get("SECURE_COOKIES", "1") == "1",
        google_event_folder_id=env.get("GOOGLE_EVENT_FOLDER_ID", ""),
        public_url=env.get("PUBLIC_URL", "").rstrip("/"),
        solapi_key=env.get("SOLAPI_KEY", ""),
        solapi_secret=env.get("SOLAPI_SECRET", ""),
        backup_dir=Path(env["BACKUP_DIR"]) if env.get("BACKUP_DIR") else None,
        app_url=env.get("APP_URL", "").rstrip("/"),
        kakao_key=env.get("KAKAO_KEY", ""),
        kakao_secret=env.get("KAKAO_SECRET", ""),
    )
