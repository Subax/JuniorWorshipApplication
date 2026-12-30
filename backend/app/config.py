"""교회 설정(church.toml)과 비밀 설정(환경 변수)."""

import os
import tomllib
from dataclasses import dataclass, field
from datetime import date, time
from functools import cached_property
from pathlib import Path
from typing import Annotated, Literal, cast

from pydantic import Field, StringConstraints

from app.textbook import Textbook, Week, fill_names, read_textbook

BACKEND = Path(__file__).resolve().parent.parent

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Place = Literal["tablet", "login", "home"]
PhotoSource = Literal["off", "google", "demo"]
FaceEngineKind = Literal["off", "opencv", "demo"]
Access = Literal["anywhere", "church"]
"""업무 서버의 접속 범위. 어디서나 또는 교회 안에서만."""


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


ALERT_TEXTS = {
    "duty": "#{이름} 선생님, #{날짜} 주일예배의 #{순서} 순서를 맡아 주셔서 감사합니다.",
    "manito_hello": "#{이름} 선생님, 새로 오신 #{신입교사} 선생님의 마니또가 되셨습니다. 먼저 안부를 전해 주세요.",
    "manito_meet": "#{이름} 선생님, 오늘 #{시각}에 #{상대} 선생님과 만나 함께 예배를 준비해 주세요.",
    "order_received": "#{교회}입니다. #{신청} 신청이 접수되었습니다.\n신청 번호: #{번호}\n금액: #{금액}원\n입금 계좌: #{계좌}\n"
    "입금자명: 아이 이름과 #{번호}\n입금 마감: #{마감일}",
    "order_paid": "#{교회}입니다. #{신청} 신청 #{번호}번의 입금 #{금액}원이 확인되었습니다. 감사합니다.",
    "event_received": "#{교회}입니다. #{신청} 신청이 접수되었습니다.\n신청 번호: #{번호}\n금액: #{금액}원\n입금 계좌: #{계좌}\n"
    "입금자명: 아이 이름과 #{번호}\n입금 마감: #{마감일}\n\n#{안내}",
    "event_paid": "#{교회}입니다. #{신청} 신청 #{번호}번의 참가가 확정되었습니다.\n\n#{안내}",
    "event_unpaid": "#{교회}입니다. #{신청} 신청 #{번호}번의 입금이 아직 확인되지 않았습니다.\n금액: #{금액}원\n입금 계좌: #{계좌}\n"
    "입금 마감: #{마감일}\n\n#{안내}",
    "event_soon": "#{교회}입니다. #{신청} 신청 #{번호}번의 준비 안내입니다.\n날짜: #{날짜}\n모임: #{모임}\n준비물: #{준비물}\n\n#{안내}",
    "event_after": "#{교회}입니다. #{신청}에 참가해 주셔서 감사합니다.\n신청 번호: #{번호}\n\n#{안내}",
    "event_seat": "#{교회}입니다. 대기하시던 #{신청}에 자리가 났습니다.\n신청 번호: #{번호}\n수락 기한: #{기한}\n\n#{안내}",
}


@dataclass(frozen=True)
class AlertSettings:
    channel_id: str
    sender_phone: str
    hour: int
    templates: dict[str, str]
    """카카오가 승인한 템플릿 번호. 문구를 바꿔도 새 번호를 등록할 때까지 이전 문구로 발송된다."""
    texts: dict[str, str] = field(default_factory=lambda: dict(ALERT_TEXTS))
    approved: dict[str, str] = field(default_factory=lambda: dict(ALERT_TEXTS))
    """templates의 번호로 승인받은 문구. texts와 다르면 승인을 기다리는 중이다."""


RECORD_TYPES = ("일상", "기도 제목", "상담", "심방")
"""아이 문서의 기록 종류. 결석 안부를 남기는 '일상'은 언제나 있어야 한다."""
RECEIPT_KINDS = ("식비", "간식", "숙소", "교통", "준비물", "강사비", "기타")


@dataclass(frozen=True)
class OrderSettings:
    """신청받는 일의 공통 설정. 계좌는 신청을 마친 보호자에게 보여 준다."""

    bank: str = ""
    number: str = ""
    holder: str = ""
    keep_days: int = 90
    """마감 뒤 신청자의 이름과 연락처를 보관하는 기간."""
    auto_send: bool = True
    """신청 확인과 입금 확인 안내를 자동으로 보낼지. 끄면 편지함의 초안으로 두고 사람이 승인한다."""

    @property
    def account_ready(self) -> bool:
        return bool(self.bank and self.number and self.holder)


@dataclass(frozen=True)
class TalentPreset:
    """달란트를 줄 때 이유와 개수를 한 번에 고르는 기준."""

    reason: Short
    amount: Annotated[int, Field(ge=1, le=1000)]


TALENT_AMOUNTS = (5, 10, 20, 30, 40, 50)


@dataclass(frozen=True)
class Award:
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,40}$")]
    name: Short
    rule: Literal["perfect", "on_time", "attitude", "choice"]
    """후보를 모으는 방법. choice는 모든 학생 중에서 직접 고른다."""
    used: bool = True


BUILT_IN_AWARDS = (
    Award("perfect", "개근상", "perfect"),
    Award("on_time", "정시 출석상", "on_time"),
    Award("attitude", "예배 태도상", "attitude"),
)


@dataclass(frozen=True)
class Perspective:
    """토론에서 생각이 멈췄을 때 뽑는 관점 카드."""

    name: Short
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


PERSPECTIVES = (
    Perspective("1학년", "1학년 아이가 고른다면 무엇이라고 할까요?"),
    Perspective("새 친구", "오늘 처음 온 아이는 어디에 서 있을까요?"),
    Perspective("말 없는 아이", "말하지 않아도 참여할 방법이 있을까요?"),
    Perspective("보호자", "집에 돌아간 아이가 무엇을 이야기할까요?"),
    Perspective("예산 0원", "돈을 쓰지 않으면 어떻게 할까요?"),
    Perspective("절반의 시간", "준비 시간이 절반이면 무엇을 남길까요?"),
    Perspective("거꾸로", "일부러 망치려면 어떻게 할까요? 그 반대는 무엇일까요?"),
    Perspective("말씀", "이 일에서 아이들이 만날 말씀은 무엇일까요?"),
)


@dataclass(frozen=True)
class Captions:
    """예배 자막의 기준. 양식과 글꼴은 교회가 정한 뒤 화면에서 입력한다."""

    long_chars: Annotated[int, Field(ge=10, le=500)] = 90
    """한 장이 이보다 길면 확인을 요청한다."""
    service_minutes: Annotated[int, Field(ge=10, le=300)] = 60
    """예배 길이. 주일 오전 9시부터 예배가 끝날 때까지 자동 전달을 멈춘다."""
    template: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    """글 파일을 가져올 때 선택할 ProPresenter 템플릿 이름."""
    font: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    """미리보기의 글꼴."""


@dataclass(frozen=True)
class AiSettings:
    """외부 AI. 관리자가 켤 때까지 아무것도 보내지 않는다."""

    provider: Literal["off", "gemini"] = "off"
    model: str = "gemini-3.5-flash"
    monthly_limit: Annotated[float, Field(ge=0, le=100)] = 5
    """한 달에 쓸 수 있는 금액(달러). 도달하면 다음 달까지 AI만 멈춘다."""


@dataclass(frozen=True)
class Background:
    picture: str
    places: Annotated[list[Place], Field(min_length=1)]
    starts_on: date | None = None
    ends_on: date | None = None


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
    textbook: Textbook
    """{교회}와 {부서}가 그대로 남아 있는 원문. 화면에는 welcome을 쓴다."""
    view_px: int
    thumb_px: int
    sync_minutes: int
    logo: str | None = None
    talents: tuple[TalentPreset, ...] = ()
    talent_amounts: tuple[int, ...] = TALENT_AMOUNTS
    """달란트를 줄 때와 쓸 때 바로 누르는 개수."""
    awards: tuple[Award, ...] = BUILT_IN_AWARDS
    absence_weeks: int = 2
    modules: frozenset[str] = frozenset()
    """켜진 모듈. 새 모듈은 관리자가 켤 때까지 꺼져 있다."""
    backgrounds: tuple[Background, ...] = ()
    perspectives: tuple[Perspective, ...] = PERSPECTIVES
    record_types: tuple[str, ...] = RECORD_TYPES
    receipt_kinds: tuple[str, ...] = RECEIPT_KINDS
    orders: OrderSettings = OrderSettings()
    captions: Captions = Captions()
    ai: AiSettings = AiSettings()
    hidden: dict[str, list[str]] = field(default_factory=dict)
    """역할마다 숨긴 화면. 규칙은 screens.py에 있다."""
    studio_ai: bool = False
    """방송실 맥의 AI 앱이 자막 도구를 쓸 수 있는지. 원고가 AI 회사로 전송되므로 관리자가 켤 때까지 꺼져 있다."""

    @cached_property
    def welcome(self) -> list[Week]:
        return fill_names(self.textbook, self.name, self.ministry).weeks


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
        textbook=read_textbook(_textbook_file(path)),
        view_px=raw["photos"]["view_px"],
        thumb_px=raw["photos"]["thumb_px"],
        sync_minutes=raw["photos"]["sync_minutes"],
        # 전에 만든 다른 교회의 설정 파일에는 이 항목이 없다.
        talent_amounts=tuple(raw.get("talents", {}).get("amounts", TALENT_AMOUNTS)),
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
    access: Access = "anywhere"
    google_event_folder_id: str = ""
    public_url: str = ""
    solapi_key: str = ""
    solapi_secret: str = ""
    backup_dir: Path | None = None
    app_url: str = ""
    kakao_key: str = ""
    kakao_secret: str = ""
    google_key_json: str = ""
    """화면에서 등록한 서비스 계정 키. google_key_file보다 우선한다."""
    gemini_key: str = ""
    kakao_js_key: str = ""
    """카카오톡 공유하기에 쓰는 JavaScript 키. 브라우저에서 쓰는 키이며 사용할 도메인은 카카오 디벨로퍼스에 등록한다."""
    secrets_key: str = ""
    """화면에서 저장한 연결 키의 암호화 키. 없으면 face_key에서 만든다."""
    updater_port: int = 8002
    tablet_pin: str = ""
    """태블릿 공용 비밀번호의 첫 값. 화면에서 정한 뒤에는 쓰지 않는다."""
    database_ready: bool = False
    """참이면 표는 이미 준비되었고, database_url은 권한이 낮은 계정의 주소이다. app/doors.py가 정한다."""
    orders_url: str = ""
    """database_ready일 때 신청 화면이 쓰는 주소."""

    @property
    def asks_new_devices(self) -> bool:
        """처음 보는 기기에 확인 번호를 묻는지. 교회 안에서만 여는 서버와 http로 여는 개발 서버는 묻지 않는다."""
        return self.access == "anywhere" and self.secure_cookies


def _choice(name: str, allowed: tuple[str, ...], usual: str = "off") -> str:
    value = os.environ.get(name, usual)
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
        access=cast(Access, _choice("ACCESS", ("anywhere", "church"), "anywhere")),
        google_event_folder_id=env.get("GOOGLE_EVENT_FOLDER_ID", ""),
        public_url=env.get("PUBLIC_URL", "").rstrip("/"),
        solapi_key=env.get("SOLAPI_KEY", ""),
        solapi_secret=env.get("SOLAPI_SECRET", ""),
        backup_dir=Path(env["BACKUP_DIR"]) if env.get("BACKUP_DIR") else None,
        app_url=env.get("APP_URL", "").rstrip("/"),
        kakao_key=env.get("KAKAO_KEY", ""),
        kakao_secret=env.get("KAKAO_SECRET", ""),
        gemini_key=env.get("GEMINI_API_KEY", ""),
        kakao_js_key=env.get("KAKAO_JS_KEY", ""),
        secrets_key=env.get("SECRETS_KEY", ""),
        updater_port=int(env.get("UPDATER_PORT", "8002")),
        tablet_pin=env.get("TABLET_PIN", "").strip(),
        database_ready=env.get("DATABASE_READY") == "1",
        orders_url=env.get("ORDERS_DATABASE_URL", ""),
    )
