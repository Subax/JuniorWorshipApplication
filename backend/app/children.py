"""아이 문서. 모든 아이가 같은 양식(child/1)을 쓰고, 고칠 때마다 판본이 남는다."""

from datetime import date
from typing import Annotated, Any, Literal

from psycopg.types.json import Jsonb
from pydantic import AfterValidator, BeforeValidator, Field, StringConstraints, TypeAdapter, ValidationError

from app.auth import Teacher
from app.db import Conn, Row
from app.deps import today
from app.forms import BadValue, Form, Refused, reason
from app.talents import waiting

SUNDAYS_SHOWN = 8


def _blank_is_unanswered(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


def _phone(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    digits = "".join(letter for letter in value if letter.isdigit())
    if len(digits) not in (10, 11) or not digits.startswith("01"):
        raise ValueError("휴대폰 번호를 다시 확인해 주세요.")
    return f"{digits[:3]}-{digits[3:-4]}-{digits[-4:]}"


def _not_future(value: date) -> date:
    if value > today():
        raise ValueError("오늘이나 그 전의 날짜를 입력해 주세요.")
    return value


def _tidy_list(value: Any) -> Any:
    """빈 글자와 중복을 없앤다. 빈 목록은 '없음', None은 '미입력'이다."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return value
    return list(dict.fromkeys(item.strip() for item in value if item.strip()))


Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Paragraph = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Text = Annotated[Line | None, BeforeValidator(_blank_is_unanswered)]
Phone = Annotated[Annotated[str, BeforeValidator(_phone)] | None, BeforeValidator(_blank_is_unanswered)]
PastDay = Annotated[Annotated[date, AfterValidator(_not_future)] | None, BeforeValidator(_blank_is_unanswered)]
Names = Annotated[Annotated[list[Line], Field(max_length=20)] | None, BeforeValidator(_tidy_list)]


class Basic(Form):
    birthday: PastDay = Field(default=None, title="생일")
    guardian: Text = Field(default=None, title="보호자")
    phone: Phone = Field(default=None, title="연락처")
    siblings: Text = Field(default=None, title="형제자매")
    likes: Text = Field(default=None, title="좋아하는 것")


class Safety(Form):
    allergies: Names = Field(default=None, title="알레르기")
    health_note: Text = Field(default=None, title="건강 주의")
    going_home: Text = Field(default=None, title="귀가 방법")
    emergency_contacts: Names = Field(default=None, title="비상 연락처")
    """한 줄에 한 명. 예: 할머니 010-0000-0000"""
    pickup_people: Names = Field(default=None, title="데려갈 수 있는 사람")


class Faith(Form):
    first_visit: PastDay = Field(default=None, title="첫 방문")
    baptism: Text = Field(default=None, title="세례")
    memorized: Text = Field(default=None, title="암송")
    favorite_song: Text = Field(default=None, title="좋아하는 찬양")


class NewRecord(Form):
    type: Line
    """설정의 '선택 목록'에 있는 종류. 새로 적을 때만 확인하므로 목록에서 뺀 종류의 기록도 열린다."""
    date: Annotated[date, AfterValidator(_not_future)]
    text: Paragraph
    next: Text = None


class Record(NewRecord):
    id: str
    author: int
    """선생님 번호. 이름은 화면에 보낼 때 붙인다."""


class ChildDocument(Form):
    form: Literal["child/1"] = Field(default="child/1", alias="schema")
    basic: Basic = Field(default_factory=Basic)
    safety: Safety = Field(default_factory=Safety)
    faith: Faith = Field(default_factory=Faith)
    records: list[Record] = Field(default_factory=list)
    custom: dict[str, str] = Field(default_factory=dict)
    """관리자가 추가한 칸의 번호와 값."""

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


SECTIONS: dict[str, type[Form]] = {"basic": Basic, "safety": Safety, "faith": Faith}
FIELD_COUNT = sum(len(section.model_fields) for section in SECTIONS.values())


class NoSuchField(Exception):
    pass


class Changed(Exception):
    """그 사이 다른 사람이 고쳤다. current는 지금 저장된 값."""

    def __init__(self, current: Any = None) -> None:
        super().__init__("그사이 다른 선생님이 수정했습니다.")
        self.current = current


def current(conn: Conn, student_id: int) -> tuple[int, ChildDocument]:
    row = conn.execute(
        "select revision, body from personal.child_revisions where student_id = %s order by revision desc limit 1", (student_id,)
    ).fetchone()
    return (row["revision"], ChildDocument.model_validate(row["body"])) if row else (0, ChildDocument())


def at(conn: Conn, student_id: int, revision: int) -> ChildDocument | None:
    if revision == 0:
        return ChildDocument()
    row = conn.execute(
        "select body from personal.child_revisions where student_id = %s and revision = %s", (student_id, revision)
    ).fetchone()
    return ChildDocument.model_validate(row["body"]) if row else None


def filled(document: ChildDocument, custom: list[Row]) -> int:
    asked = sum(value is not None for section in SECTIONS for _, value in getattr(document, section))
    return asked + sum(str(field["id"]) in document.custom for field in custom)


def set_field(conn: Conn, student_id: int, section: str, field: str, before: Any, after: Any, me: Teacher) -> int:
    if section == "custom":
        return _set_custom(conn, student_id, field, before, after, me)
    form = SECTIONS.get(section)
    if form is None or field not in form.model_fields:
        raise NoSuchField
    revision, document = _hold(conn, student_id)
    saved = getattr(document, section).model_dump(mode="json")
    if saved[field] != before:
        raise Changed(saved[field])
    try:
        setattr(document, section, form.model_validate({**saved, field: after}))
    except ValidationError as error:
        raise BadValue(reason(error)) from None
    return save(conn, student_id, revision, document, f"{form.model_fields[field].title} 수정", me)


def _set_custom(conn: Conn, student_id: int, field: str, before: Any, after: Any, me: Teacher) -> int:
    known = next((each for each in custom_fields(conn) if str(each["id"]) == field), None)
    if known is None:
        raise NoSuchField
    revision, document = _hold(conn, student_id)
    if document.custom.get(field) != before:
        raise Changed(document.custom.get(field))
    value = custom_value(known, after)
    document.custom.pop(field, None)
    if value is not None:
        document.custom[field] = value
    return save(conn, student_id, revision, document, f"{known['name']} 수정", me)


def custom_value(field: Row, after: Any) -> str | None:
    """관리자가 추가한 칸에 넣을 값을 확인한다."""
    try:
        value = TypeAdapter(Text).validate_python(after)
        if value is not None and field["kind"] == "date":
            value = TypeAdapter(date).validate_python(value).isoformat()
    except ValidationError as error:
        raise BadValue(reason(error)) from None
    if value is not None and field["kind"] == "choice" and value not in field["choices"]:
        raise BadValue("목록에 있는 것을 선택해 주세요.")
    return value


def custom_fields(conn: Conn, hidden: bool = False) -> list[Row]:
    """관리자가 추가한 칸. hidden이면 숨긴 칸도 함께 돌려준다."""
    return conn.execute(
        "select id, name, kind, choices, hidden from child_fields where %s or not hidden order by id", (hidden,)
    ).fetchall()


def add_record(conn: Conn, student_id: int, record: NewRecord, me: Teacher) -> int:
    revision, document = _hold(conn, student_id)
    # 복구로 사라진 기록의 번호를 다시 쓰지 않도록 판본 번호를 붙인다.
    made = Record(**dict(record), id=f"R-{revision + 1}", author=me.id)
    document.records = sorted([made, *document.records], key=lambda r: r.date, reverse=True)
    return save(conn, student_id, revision, document, f"{record.type} 기록 추가", me)


def remove_record(conn: Conn, student_id: int, record_id: str, me: Teacher) -> int:
    """방금 추가한 기록을 실행 취소한다. 이전 판본에는 그대로 남는다."""
    revision, document = _hold(conn, student_id)
    kept = [record for record in document.records if record.id != record_id]
    if len(kept) == len(document.records):
        raise Refused("아이 문서에서 기록을 찾을 수 없습니다. 아이 문서에서 직접 확인해 주세요.")
    document.records = kept
    return save(conn, student_id, revision, document, "기록 추가 실행 취소", me)


def restore(conn: Conn, student_id: int, revision: int, seen: int, me: Teacher) -> int | None:
    """이전 판본의 내용을 새 판본으로 저장한다. 없는 판본이면 None."""
    latest, _ = _hold(conn, student_id)
    if latest != seen:
        raise Changed
    document = at(conn, student_id, revision)
    if document is None:
        return None
    label = f"{revision}번 내용으로 복구" if revision else "처음 상태로 복구"
    return save(conn, student_id, latest, document, label, me)


def history(conn: Conn, student_id: int) -> list[Row]:
    return conn.execute(
        """select r.revision, r.change, t.name as teacher, r.saved_at
           from personal.child_revisions r join teachers t on t.id = r.teacher_id
           where r.student_id = %s order by r.revision desc""",
        (student_id,),
    ).fetchall()


def for_screen(conn: Conn, document: ChildDocument) -> dict[str, Any]:
    """기록마다 작성한 선생님의 이름을 붙인다."""
    names = {
        row["id"]: row["name"]
        for row in conn.execute("select id, name from teachers where id = any(%s)", ([r.author for r in document.records],))
    }
    body = document.dump()
    open_fields = {str(field["id"]) for field in custom_fields(conn)}
    body["custom"] = {field: value for field, value in body["custom"].items() if field in open_fields}
    for record in body["records"]:
        record["author_name"] = names[record["author"]]
    return body


def automatic(conn: Conn, student_id: int) -> dict[str, Any]:
    """출석과 달란트는 문서에 저장하지 않고 원래 기록에서 읽는다."""
    return {
        "sundays": conn.execute(
            """select d.held_on, case when a.late then 'late' when a.late = false then 'on_time'
                      when n.student_id is not null then 'absent' end as state
               from (select %(day)s::date - extract(dow from %(day)s::date)::int - 7 * n as held_on
                     from generate_series(0, %(shown)s - 1) n) d
               left join attendance a on a.held_on = d.held_on and a.student_id = %(id)s
               left join absences n on n.held_on = d.held_on and n.student_id = %(id)s order by d.held_on""",
            {"day": today(), "shown": SUNDAYS_SHOWN, "id": student_id},
        ).fetchall(),
        "balance": waiting(conn, student_id)["balance"],
    }


def for_export(conn: Conn, document: ChildDocument) -> dict[str, Any]:
    """추가한 칸은 번호 대신 이름으로 내보낸다. 숨긴 칸도 포함한다."""
    names = {str(field["id"]): field["name"] for field in custom_fields(conn, hidden=True)}
    return {**document.dump(), "custom": {names[field]: value for field, value in document.custom.items()}}


def _hold(conn: Conn, student_id: int) -> tuple[int, ChildDocument]:
    """같은 아이를 동시에 고치지 않도록 학생 행을 잠근 뒤 읽는다."""
    conn.execute("select 1 from students where id = %s for update", (student_id,))
    return current(conn, student_id)


def save(conn: Conn, student_id: int, revision: int, document: ChildDocument, change: str, me: Teacher) -> int:
    conn.execute(
        "insert into personal.child_revisions (student_id, revision, body, change, teacher_id) values (%s, %s, %s, %s, %s)",
        (student_id, revision + 1, Jsonb(document.dump()), change, me.id),
    )
    return revision + 1
