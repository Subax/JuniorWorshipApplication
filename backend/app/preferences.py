"""화면에서 바꾸는 교회 설정. 저장한 값이 없는 항목은 설정 파일(church.toml)의 값을 쓴다.

읽는 쪽은 current()로 요청이나 주기마다 새로 읽는다. 그래서 앱을 다시 시작하지 않아도 바로 반영된다.
항목을 추가할 때는 양식 하나와 SECTIONS의 한 줄을 추가한다.
"""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import time
from typing import Annotated, Any, Literal, LiteralString, get_args

from psycopg.types.json import Jsonb
from pydantic import Field, StringConstraints, TypeAdapter, ValidationError, field_validator, model_validator

from app import ai, colors, screens
from app.config import (
    ALERT_TEXTS, BUILT_IN_AWARDS, RECEIPT_KINDS, RECORD_TYPES, AiSettings, AlertSettings, Award, Background, Captions, Church, FaceThresholds,
    OrderSettings, Perspective, Short, TalentPreset, Theme,
)
from app.db import Conn, Row
from app.forms import BadValue, Form, Refused, reason
from app.textbook import Textbook

Module = Literal[
    "discussion", "orders", "events", "wiki", "drive", "captions", "sound", "care", "roster", "safety", "lesson", "weekly"
]
ALERT_VARIABLES = {
    "duty": ("이름", "날짜", "순서"),
    "manito_hello": ("이름", "신입교사"),
    "manito_meet": ("이름", "상대", "시각"),
    "order_received": ("교회", "신청", "번호", "금액", "계좌", "마감일"),
    "order_paid": ("교회", "신청", "번호", "금액"),
    "event_received": ("교회", "신청", "번호", "금액", "계좌", "마감일", "안내"),
    "event_paid": ("교회", "신청", "번호", "안내"),
    "event_unpaid": ("교회", "신청", "번호", "금액", "계좌", "마감일", "안내"),
    "event_soon": ("교회", "신청", "번호", "날짜", "모임", "준비물", "안내"),
    "event_after": ("교회", "신청", "번호", "안내"),
    "event_seat": ("교회", "신청", "번호", "기한", "안내"),
}
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Ratio = Annotated[float, Field(ge=0, le=1)]


class ChurchForm(Form):
    name: Short
    ministry: Short
    logo: str | None = None


class ThemeForm(Form):
    main: Color
    ink: Color | None = None
    button: Color | None = None
    paper: Color | None = None

    @model_validator(mode="after")
    def text_is_readable(self) -> "ThemeForm":
        """화면에서는 대표 색만 고른다. 나머지 색은 글자가 잘 보이도록 서버가 정한다."""
        if self.ink and self.button and self.paper:
            if not colors.readable(Theme(self.main, self.ink, self.button, self.paper)):
                raise ValueError("글자가 잘 보이지 않는 색입니다. 다른 색을 선택해 주세요.")
            return self
        theme = colors.theme_for(self.main)
        if theme is None:
            raise ValueError("색이 어두워 글자가 잘 보이지 않습니다. 더 밝은 색을 선택해 주세요.")
        self.main, self.ink, self.button, self.paper = theme.main, theme.ink, theme.button, theme.paper
        return self


class MottosForm(Form):
    years: dict[Annotated[int, Field(ge=2000, le=2100)], Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]]


class WorshipForm(Form):
    starts_at: time


class GradesForm(Form):
    min: Annotated[int, Field(ge=1, le=12)]
    max: Annotated[int, Field(ge=1, le=12)]

    @model_validator(mode="after")
    def in_order(self) -> "GradesForm":
        if self.min > self.max:
            raise ValueError("시작 학년은 마지막 학년보다 클 수 없습니다.")
        return self


class TalentsForm(Form):
    presets: Annotated[list[TalentPreset], Field(max_length=12)]
    amounts: Annotated[list[Annotated[int, Field(ge=1, le=1000)]], Field(min_length=1, max_length=8)] | None = None
    """개수 버튼. 이 버튼이 생기기 전에 저장한 설정에는 없으며, 그때는 설정 파일의 값을 쓴다."""


class AwardsForm(Form):
    kinds: Annotated[list[Award], Field(max_length=12)]

    @model_validator(mode="after")
    def built_ins_stay(self) -> "AwardsForm":
        found = {kind.id: kind.rule for kind in self.kinds}
        if len(found) != len(self.kinds):
            raise ValueError("같은 시상이 두 번 들어 있습니다.")
        if any(found.get(built_in.id) != built_in.rule for built_in in BUILT_IN_AWARDS):
            raise ValueError("기본 시상은 삭제 대신 사용 중지로 바꿔 주세요.")
        if any(kind.rule != "choice" for kind in self.kinds if kind.id not in {b.id for b in BUILT_IN_AWARDS}):
            raise ValueError("추가한 시상은 수상자를 직접 선택합니다.")
        return self


class AbsenceForm(Form):
    weeks: Annotated[int, Field(ge=1, le=12)]


class FacesForm(Form):
    auto: Ratio
    ask: Ratio
    margin: Ratio
    near: Ratio
    template_days: Annotated[int, Field(ge=1, le=365)]

    @model_validator(mode="after")
    def in_order(self) -> "FacesForm":
        if self.ask > self.auto:
            raise ValueError("확인 요청 기준은 자동 분류 기준보다 클 수 없습니다.")
        return self


class ApprovedText(Form):
    template_id: str
    text: str


class AlertsForm(Form):
    channel_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
    sender_phone: Annotated[str, StringConstraints(pattern=r"^[0-9]{0,11}$")]
    hour: Annotated[int, Field(ge=8, le=20)]
    texts: dict[str, Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]]
    approved: dict[str, ApprovedText] = Field(default_factory=dict)
    """승인받은 문구. approve()로만 바뀐다."""

    @model_validator(mode="after")
    def variables_exist(self) -> "AlertsForm":
        if set(self.texts) - set(ALERT_VARIABLES):
            raise ValueError("알림 종류를 다시 확인해 주세요.")
        # 알림 종류가 늘기 전에 저장한 값에는 새 문구가 없다.
        self.texts = ALERT_TEXTS | self.texts
        for name, text in self.texts.items():
            for variable in re.findall(r"#\{([^}]*)\}", text):
                if variable not in ALERT_VARIABLES[name]:
                    known = ", ".join(f"#{{{each}}}" for each in ALERT_VARIABLES[name])
                    raise ValueError(f"#{{{variable}}}은(는) 사용할 수 없습니다. 사용 가능: {known}")
        return self


class ModulesForm(Form):
    on: list[Module]


class PerspectivesForm(Form):
    cards: Annotated[list[Perspective], Field(min_length=1, max_length=30)]


Choice = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)]


class ChoicesForm(Form):
    """선생님이 고르는 목록. 이름을 그대로 저장하므로, 목록에서 빼도 이미 적은 기록은 남는다."""

    records: Annotated[list[Choice], Field(max_length=20)]
    receipts: Annotated[list[Choice], Field(max_length=20)]

    @model_validator(mode="after")
    def always_there(self) -> "ChoicesForm":
        for names, needed in ((self.records, RECORD_TYPES[0]), (self.receipts, RECEIPT_KINDS[-1])):
            if "" in names:
                raise ValueError("비어 있는 칸이 있습니다. 이름을 입력하거나 삭제해 주세요.")
            if len(set(names)) != len(names):
                raise ValueError("같은 이름이 두 번 들어 있습니다.")
            if needed not in names:
                raise ValueError(f"'{needed}'은(는) 목록에서 뺄 수 없습니다.")
        return self


class OrdersForm(Form):
    bank: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)]
    number: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9-]{0,30}$")]
    holder: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
    keep_days: Annotated[int, Field(ge=30, le=365)]
    auto_send: bool

    @model_validator(mode="after")
    def whole_account(self) -> "OrdersForm":
        if len({bool(self.bank), bool(self.number), bool(self.holder)}) > 1:
            raise ValueError("은행 이름, 계좌번호, 예금주를 모두 입력해 주세요.")
        return self


class CaptionsForm(Form):
    style: Captions


class AiForm(Form):
    provider: Literal["off", "gemini"]
    model: str
    monthly_limit: float

    @field_validator("monthly_limit")
    @classmethod
    def limit_is_small(cls, amount: float) -> float:
        if not 0 <= amount <= 100:
            raise ValueError("월 한도는 0달러에서 100달러까지 정할 수 있습니다. 숫자를 잘못 적어 요금이 크게 나오는 일을 막기 위한 범위입니다.")
        return amount

    @model_validator(mode="after")
    def price_is_known(self) -> "AiForm":
        if self.model not in ai.PRICES:
            raise ValueError(f"요금을 확인한 모델만 선택할 수 있습니다: {', '.join(ai.PRICES)}")
        return self


class StudioAiForm(Form):
    on: bool


class ScreensForm(Form):
    hidden: dict[str, list[str]]

    @model_validator(mode="after")
    def only_known(self) -> "ScreensForm":
        self.hidden = screens.known(self.hidden)
        return self


class BackgroundsForm(Form):
    items: Annotated[list[Background], Field(max_length=30)]

    @model_validator(mode="after")
    def dates_in_order(self) -> "BackgroundsForm":
        if any(item.starts_on and item.ends_on and item.starts_on > item.ends_on for item in self.items):
            raise ValueError("배경의 시작일은 종료일보다 늦을 수 없습니다.")
        return self


@dataclass(frozen=True)
class Section:
    name: str
    form: type[Form] | type[Textbook]
    read: Callable[[Church], dict[str, Any]]
    put: Callable[[Church, Any], Church]


def _put_theme(church: Church, form: ThemeForm) -> Church:
    assert form.ink and form.button and form.paper
    return replace(church, theme=Theme(form.main, form.ink, form.button, form.paper))


def _read_alerts(church: Church) -> dict[str, Any]:
    alerts = church.alerts
    approved = {
        name: {"template_id": number, "text": alerts.approved.get(name, "")} for name, number in alerts.templates.items() if number
    }
    return {
        "channel_id": alerts.channel_id, "sender_phone": alerts.sender_phone, "hour": alerts.hour,
        "texts": alerts.texts, "approved": approved,
    }


def _put_alerts(church: Church, form: AlertsForm) -> Church:
    return replace(
        church,
        alerts=AlertSettings(
            form.channel_id, form.sender_phone, form.hour,
            templates={name: found.template_id for name, found in form.approved.items()},
            texts=form.texts,
            approved={name: found.text for name, found in form.approved.items()},
        ),
    )


SECTIONS: dict[str, Section] = {
    "church": Section(
        "교회 이름", ChurchForm, lambda c: {"name": c.name, "ministry": c.ministry, "logo": c.logo},
        lambda c, f: replace(c, name=f.name, ministry=f.ministry, logo=f.logo),
    ),
    "theme": Section("대표 색", ThemeForm, lambda c: asdict(c.theme), _put_theme),
    "backgrounds": Section(
        "배경 사진", BackgroundsForm, lambda c: {"items": [asdict(item) for item in c.backgrounds]},
        lambda c, f: replace(c, backgrounds=tuple(f.items)),
    ),
    "mottos": Section(
        "표어", MottosForm, lambda c: {"years": c.mottos}, lambda c, f: replace(c, mottos=c.mottos | f.years)
    ),
    "worship": Section(
        "예배 시각", WorshipForm, lambda c: {"starts_at": c.worship_starts_at}, lambda c, f: replace(c, worship_starts_at=f.starts_at)
    ),
    "grades": Section(
        "학년 범위", GradesForm, lambda c: {"min": c.grades[0], "max": c.grades[-1]},
        lambda c, f: replace(c, grades=range(f.min, f.max + 1)),
    ),
    "talents": Section(
        "달란트 기준", TalentsForm, lambda c: {"presets": [asdict(item) for item in c.talents], "amounts": list(c.talent_amounts)},
        lambda c, f: replace(c, talents=tuple(f.presets), talent_amounts=tuple(sorted(set(f.amounts or c.talent_amounts)))),
    ),
    "awards": Section(
        "시상 종류", AwardsForm, lambda c: {"kinds": [asdict(item) for item in c.awards]},
        lambda c, f: replace(c, awards=tuple(f.kinds)),
    ),
    "absence": Section(
        "결석 알림 기준", AbsenceForm, lambda c: {"weeks": c.absence_weeks}, lambda c, f: replace(c, absence_weeks=f.weeks)
    ),
    "faces": Section(
        "얼굴 인식 기준", FacesForm, lambda c: asdict(c.faces), lambda c, f: replace(c, faces=FaceThresholds(**f.model_dump()))
    ),
    "alerts": Section("알림 문구", AlertsForm, _read_alerts, _put_alerts),
    "textbook": Section(
        "새 친구 교재", Textbook, lambda c: c.textbook.model_dump(), lambda c, f: replace(c, textbook=f)
    ),
    "perspectives": Section(
        "토론 관점 카드", PerspectivesForm, lambda c: {"cards": [asdict(card) for card in c.perspectives]},
        lambda c, f: replace(c, perspectives=tuple(f.cards)),
    ),
    "choices": Section(
        "선택 목록", ChoicesForm, lambda c: {"records": list(c.record_types), "receipts": list(c.receipt_kinds)},
        lambda c, f: replace(c, record_types=tuple(f.records), receipt_kinds=tuple(f.receipts)),
    ),
    "orders": Section(
        "신청과 입금 계좌", OrdersForm, lambda c: asdict(c.orders), lambda c, f: replace(c, orders=OrderSettings(**f.model_dump()))
    ),
    "captions": Section(
        "예배 자막", CaptionsForm, lambda c: {"style": asdict(c.captions)}, lambda c, f: replace(c, captions=f.style)
    ),
    "ai": Section("AI", AiForm, lambda c: asdict(c.ai), lambda c, f: replace(c, ai=AiSettings(**f.model_dump()))),
    "screens": Section(
        "역할별 화면", ScreensForm, lambda c: {"hidden": {role: c.hidden.get(role, []) for role in screens.ROLES}},
        lambda c, f: replace(c, hidden=f.hidden),
    ),
    "studio_ai": Section("방송실 AI 도구", StudioAiForm, lambda c: {"on": c.studio_ai}, lambda c, f: replace(c, studio_ai=f.on)),
    "modules": Section(
        "사용하는 기능", ModulesForm, lambda c: {"on": sorted(c.modules)}, lambda c, f: replace(c, modules=frozenset(f.on))
    ),
}
MODULES: tuple[str, ...] = get_args(Module)


def current(conn: Conn, base: Church) -> Church:
    return _apply(base, conn.execute("select key, value from church_settings").fetchall())


def shown(conn: Conn, base: Church) -> Church:
    """로그인 전 화면과 교회 밖에 열린 서버에서 쓴다. 그 서버의 권한으로 읽을 수 있는 항목만 반영한다."""
    return _apply(base, conn.execute("select key, value from shown_settings").fetchall())


def _apply(church: Church, rows: list[Row]) -> Church:
    for row in rows:
        if (section := SECTIONS.get(row["key"])) is None:
            continue
        try:
            church = section.put(church, section.form.model_validate(row["value"]))
        except ValidationError:
            continue  # 양식이 바뀌어 읽을 수 없는 값은 설정 파일의 값으로 대신한다.
    return church


def values(church: Church) -> dict[str, dict[str, Any]]:
    return {key: _dump(section.read(church)) for key, section in SECTIONS.items()}


def alert_states(church: Church) -> dict[str, str]:
    alerts = church.alerts

    def state(name: str) -> str:
        if not alerts.templates.get(name):
            return "미등록"
        return "승인" if alerts.approved.get(name) == alerts.texts[name] else "승인 대기"

    return {name: state(name) for name in ALERT_VARIABLES}


def check(conn: Conn, church: Church, key: str, raw: Any) -> dict[str, Any]:
    """저장할 모양으로 정리한 값. 맞지 않으면 BadValue. 아무것도 저장하지 않는다."""
    section = SECTIONS[key]
    if key == "alerts" and isinstance(raw, dict):
        raw = {**raw, "approved": _read_alerts(church)["approved"]}
    try:
        form = section.form.model_validate(raw)
    except ValidationError as error:
        raise BadValue(reason(error)) from None
    changed = section.put(church, form)
    pictures = {item.picture for item in changed.backgrounds} | ({changed.logo} if changed.logo else set())
    known = {row["id"] for row in conn.execute("select id from church_pictures where id = any(%s)", (list(pictures),))}
    if pictures - known:
        raise BadValue("사진을 찾을 수 없습니다. 다시 올려 주세요.")
    return _dump(section.read(changed))


def save(conn: Conn, church: Church, key: str, raw: Any, teacher_id: int) -> dict[str, Any]:
    value = check(conn, church, key, raw)
    if key == "awards":
        _keep_awarded_kinds(conn, {kind["id"] for kind in value["kinds"]})
    _store(conn, key, value, teacher_id)
    return value


def approve(conn: Conn, church: Church, name: str, template_id: str, teacher_id: int) -> None:
    """카카오의 승인을 받은 뒤 새 템플릿 번호를 등록한다. 이때부터 지금 문구로 발송된다."""
    value = _read_alerts(church)
    value["approved"][name] = {"template_id": template_id, "text": church.alerts.texts[name]}
    _store(conn, "alerts", _dump(value), teacher_id)


def changes(conn: Conn, key: str | None) -> list[Row]:
    rows = conn.execute(
        """select c.id, c.key, c.before, c.after, c.changed_at, t.name as teacher
           from setting_changes c join teachers t on t.id = c.teacher_id
           where %(key)s::text is null or c.key = %(key)s order by c.id desc limit 100""",
        {"key": key},
    ).fetchall()
    for row in rows:
        row["name"] = SECTIONS[row["key"]].name if row["key"] in SECTIONS else row["key"]
    return rows


def undo(conn: Conn, change_id: int, teacher_id: int) -> str | None:
    """그 변경 이전의 값으로 되돌린다. 되돌린 일도 변경 기록에 남는다. 없는 기록이면 None."""
    row = conn.execute("select key, before from setting_changes where id = %s", (change_id,)).fetchone()
    if row is None:
        return None
    if row["key"] == "awards":
        kinds = row["before"]["kinds"] if row["before"] else [asdict(kind) for kind in BUILT_IN_AWARDS]
        _keep_awarded_kinds(conn, {kind["id"] for kind in kinds})
    _store(conn, row["key"], row["before"], teacher_id)
    return str(row["key"])


def _store(conn: Conn, key: str, value: Any, teacher_id: int) -> None:
    conn.execute("select pg_advisory_xact_lock(7315)")
    row = conn.execute("select value from church_settings where key = %s", (key,)).fetchone()
    before = row["value"] if row else None
    if before == value:
        return
    if value is None:
        conn.execute("delete from church_settings where key = %s", (key,))
    else:
        conn.execute(
            "insert into church_settings values (%s, %s) on conflict (key) do update set value = excluded.value", (key, Jsonb(value))
        )
    insert: LiteralString = "insert into setting_changes (key, before, after, teacher_id) values (%s, %s, %s, %s)"
    conn.execute(insert, (key, _json(before), _json(value), teacher_id))


def _json(value: Any) -> Jsonb | None:
    return None if value is None else Jsonb(value)


def _dump(value: Any) -> dict[str, Any]:
    """날짜와 시각을 글자로 바꾼다."""
    dumped: dict[str, Any] = TypeAdapter(dict[str, Any]).dump_python(value, mode="json")
    return dumped


def _keep_awarded_kinds(conn: Conn, kinds: set[str]) -> None:
    if any(row["kind"] not in kinds for row in conn.execute("select distinct kind from awards")):
        raise Refused("수상 기록이 있는 시상은 삭제할 수 없습니다. 사용 중지로 바꿔 주세요.")
