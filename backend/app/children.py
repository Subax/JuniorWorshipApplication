"""아이 문서. 모든 아이가 같은 양식(child/1)을 쓰고, 고칠 때마다 판본이 남는다."""

from datetime import date
from typing import Annotated, Any, Literal

from psycopg.types.json import Jsonb
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, ValidationError

from app.auth import Teacher
from app.db import Conn, Row
from app.deps import today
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
        raise ValueError("오늘까지의 날짜만 입력이 가능합니다.")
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


class _Form(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Basic(_Form):
    birthday: PastDay = Field(default=None, title="생일")
    guardian: Text = Field(default=None, title="보호자")
    phone: Phone = Field(default=None, title="연락처")
    siblings: Text = Field(default=None, title="형제자매")
    likes: Text = Field(default=None, title="좋아하는 것")


class Safety(_Form):
    allergies: Names = Field(default=None, title="알레르기")
    health_note: Text = Field(default=None, title="건강 주의")
    going_home: Text = Field(default=None, title="귀가 방법")


class Faith(_Form):
    first_visit: PastDay = Field(default=None, title="첫 방문")
    baptism: Text = Field(default=None, title="세례")
    memorized: Text = Field(default=None, title="암송")
    favorite_song: Text = Field(default=None, title="좋아하는 찬양")


class NewRecord(_Form):
    type: Literal["심방", "상담", "기도 제목", "일상"]
    date: Annotated[date, AfterValidator(_not_future)]
    text: Paragraph
    next: Text = None


class Record(NewRecord):
    id: str
    author: int
    """선생님 번호. 이름은 화면에 보낼 때 붙인다."""


class ChildDocument(_Form):
    form: Literal["child/1"] = Field(default="child/1", alias="schema")
    basic: Basic = Field(default_factory=Basic)
    safety: Safety = Field(default_factory=Safety)
    faith: Faith = Field(default_factory=Faith)
    records: list[Record] = Field(default_factory=list)
    custom: dict[str, str] = Field(default_factory=dict)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


SECTIONS: dict[str, type[_Form]] = {"basic": Basic, "safety": Safety, "faith": Faith}
FIELD_COUNT = sum(len(section.model_fields) for section in SECTIONS.values())


class NoSuchField(Exception):
    pass


class BadValue(Exception):
    """양식에 맞지 않는 값. 문구를 교사에게 그대로 보여 준다."""


class Changed(Exception):
    """그 사이 다른 사람이 고쳤다. current는 지금 저장된 값."""

    def __init__(self, current: Any = None) -> None:
        super().__init__("그 사이 다른 선생님이 수정했습니다.")
        self.current = current


def may_open(conn: Conn, me: Teacher, student_id: int) -> bool:
    if me.role == "admin":
        return True
    return (
        conn.execute(
            """select 1 from students s join class_teachers c using (class_id) where s.id = %s and c.teacher_id = %s""",
            (student_id, me.id),
        ).fetchone()
        is not None
    )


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


def filled(document: ChildDocument) -> int:
    return sum(value is not None for section in SECTIONS for _, value in getattr(document, section))


def set_field(conn: Conn, student_id: int, section: str, field: str, before: Any, after: Any, me: Teacher) -> int:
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
        raise BadValue(_reason(error)) from None
    return _save(conn, student_id, revision, document, f"{form.model_fields[field].title} 수정", me)


def add_record(conn: Conn, student_id: int, record: NewRecord, me: Teacher) -> int:
    revision, document = _hold(conn, student_id)
    # 복구로 사라진 기록의 번호를 다시 쓰지 않도록 판본 번호를 붙인다.
    made = Record(**dict(record), id=f"R-{revision + 1}", author=me.id)
    document.records = sorted([made, *document.records], key=lambda r: r.date, reverse=True)
    return _save(conn, student_id, revision, document, f"{record.type} 기록 추가", me)


def restore(conn: Conn, student_id: int, revision: int, seen: int, me: Teacher) -> int | None:
    """이전 판본의 내용을 새 판본으로 저장한다. 없는 판본이면 None."""
    latest, _ = _hold(conn, student_id)
    if latest != seen:
        raise Changed
    document = at(conn, student_id, revision)
    if document is None:
        return None
    label = f"{revision}번 내용으로 복구" if revision else "처음 상태로 복구"
    return _save(conn, student_id, latest, document, label, me)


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
    for record in body["records"]:
        record["author_name"] = names[record["author"]]
    return body


def automatic(conn: Conn, student_id: int) -> dict[str, Any]:
    """출석과 달란트는 문서에 저장하지 않고 원래 기록에서 읽는다."""
    return {
        "sundays": conn.execute(
            """select d.held_on, case when a.late then 'late' when a.late = false then 'on_time' end as state
               from (select %(day)s::date - extract(dow from %(day)s::date)::int - 7 * n as held_on
                     from generate_series(0, %(shown)s - 1) n) d
               left join attendance a on a.held_on = d.held_on and a.student_id = %(id)s order by d.held_on""",
            {"day": today(), "shown": SUNDAYS_SHOWN, "id": student_id},
        ).fetchall(),
        "balance": waiting(conn, student_id)["balance"],
    }


def _hold(conn: Conn, student_id: int) -> tuple[int, ChildDocument]:
    """같은 아이를 동시에 고치지 않도록 학생 행을 잠근 뒤 읽는다."""
    conn.execute("select 1 from students where id = %s for update", (student_id,))
    return current(conn, student_id)


def _save(conn: Conn, student_id: int, revision: int, document: ChildDocument, change: str, me: Teacher) -> int:
    conn.execute(
        "insert into personal.child_revisions (student_id, revision, body, change, teacher_id) values (%s, %s, %s, %s, %s)",
        (student_id, revision + 1, Jsonb(document.dump()), change, me.id),
    )
    return revision + 1


def _reason(error: ValidationError) -> str:
    first = error.errors()[0]
    if first["type"] == "value_error":
        return str(first["ctx"]["error"])
    if first["type"] == "string_too_long":
        return f"{first['ctx']['max_length']}자까지 입력이 가능합니다."
    return "입력한 내용을 다시 확인해 주세요."
