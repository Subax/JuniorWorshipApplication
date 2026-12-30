"""엑셀 명단. 파일을 읽어 줄마다 문제를 알려 주고, 저장은 사람이 확인한 뒤에 한다."""

import io
import re
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from pydantic import ValidationError

from app import children, roster_ai, roster_book, roster_table
from app.ai import Desk
from app.auth import Teacher
from app.config import Church
from app.db import Conn, Row
from app.deps import today
from app.forms import BadValue, reason
from app.roster_book import MAX_BYTES as MAX_BYTES
from app.roster_book import Page
from app.roster_table import COLUMNS, Column, Table
from app.roster_table import MAX_STUDENTS as MAX_ROWS


def form() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "학생 명단"
    sheet.append(COLUMNS)
    guide = book.create_sheet("입력 방법")
    for line in (
        "'학생 명단' 시트의 둘째 줄부터 한 줄에 한 명씩 입력합니다.",
        "이름, 학년, 동의서 날짜는 꼭 필요합니다. 학년은 숫자로 입력합니다.",
        "반은 비워 둘 수 있습니다. 앱에 먼저 만든 반의 이름과 같아야 합니다.",
        "동의서 날짜는 보호자가 등록 동의서에 서명한 날입니다. 예: 2026-12-20",
    ):
        guide.append((line,))
    for each, widths in ((sheet, (16, 8, 16, 16)), (guide, (80,))):
        for letter, width in zip("ABCD", widths, strict=False):
            each.column_dimensions[letter].width = width
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for (cell,) in sheet.iter_rows(min_row=2, max_row=MAX_ROWS + 1, min_col=4, max_col=4):
        cell.number_format = "yyyy-mm-dd"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def preview(conn: Conn, desk: Desk, church: Church, name: str, data: bytes, chosen: list[Table] | None) -> dict[str, Any]:
    """파일을 읽어 학생과 문제를 알려 준다. 아무것도 저장하지 않는다. chosen은 사람이 화면에서 고친 표."""
    pages = roster_book.read(name, data)
    rooms = [row["name"] for row in conn.execute("select name from classes order by name")]
    how: roster_ai.How = "person"
    why = None
    form = roster_table.is_form(pages)
    if form:
        pages = pages[:1]
    if chosen is not None:
        tables = roster_table.sound(pages, chosen)
    elif form:
        tables, how = roster_table.of_form(pages), "form"
    else:
        tables, how, why = roster_ai.find(desk, pages, rooms)
    custom = children.custom_fields(conn)
    if chosen is None:
        tables = [_rescued(pages[table.sheet - 1], table, custom) for table in tables]
    found, left = roster_table.students(pages, tables, rooms, today().year, blanks=form)
    if form and not found:
        raise BadValue("입력한 학생이 없습니다.")
    return {
        **answer(conn, church, [vars(student) for student in found]), "how": how, "reason": why, "tables": [_shown(pages, table) for table in tables],
        "left_out": [{"where": where, "text": text} for where, text in left[: roster_table.MAX_LEFT]], "left_out_count": len(left), "fields": _fields(custom),
    }


def answer(conn: Conn, church: Church, rows: list[dict[str, Any]]) -> dict[str, Any]:
    checked = check(conn, church, rows)
    wrong = sum(bool(row["problems"]) for row in checked)
    return {"rows": checked, "ready": len(checked) - wrong, "problems": wrong}


_HEALTH = re.compile("알레르기|알러지|천식|아토피|경련|발작|복용|수술|질환|질병")


def _rescued(page: Page, table: Table, custom: list[Row]) -> Table:
    """읽지 않을 칸 중에 아이 문서에 넣을 것이 있는지 한 번 더 본다. 값은 이 서버 안에서만 본다.

    '학교'처럼 이 교회가 추가한 칸은 이름으로 찾고, 건강 이야기가 적힌 비고는 건강 칸에 넣는다. 확실하지 않으면 사람이 확인한다.
    """
    columns = []
    taken = {column.means for column in table.columns}
    for column in table.columns:
        means, unsure = column.means, column.unsure
        if means == "other":
            title = roster_table.title_of(page, table, column.at).replace(" ", "")
            free = [(f"custom:{field['id']}", field["name"].replace(" ", "")) for field in custom if f"custom:{field['id']}" not in taken]
            exact = next((key for key, name in free if title and name in title), None)
            near = next((key for key, name in free if len(title) > 1 and title in name), None)
            if exact or near:
                means, unsure = exact or near or means, exact is None
            elif any(_HEALTH.search(roster_table.text_of(page.cell(line, column.at))) for line in range(table.first, table.last + 1)):
                means, unsure = "health_note", True
            taken.add(means)
        columns.append(Column(at=column.at, means=means, unsure=unsure))
    return table.model_copy(update={"columns": columns})


def _shown(pages: list[Page], table: Table) -> dict[str, Any]:
    """화면에서 칸을 확인하고 고칠 표. 칸마다 제목과 첫 값을 보여 준다."""
    page = pages[table.sheet - 1]

    def example(at: int) -> str:
        return next((text for line in range(table.first, table.last + 1) if (text := roster_table.text_of(page.cell(line, at)))), "")[:30]

    columns = [{**column.model_dump(), "title": roster_table.title_of(page, table, column.at)[:40], "example": example(column.at)} for column in table.columns]
    return {**table.model_dump(), "columns": columns, "sheet_name": page.title}


_LISTS = ("allergies", "emergency_contacts", "pickup_people")
_PLACES = {field: (section, form) for section, form in children.SECTIONS.items() for field in form.model_fields}


def _fields(custom: list[Row]) -> list[dict[str, str]]:
    """칸의 뜻으로 고를 수 있는 것."""
    core = (("name", "이름"), ("grade", "학년"), ("class", "반"), ("grade_class", "학년과 반"), ("signed", "동의서 날짜"))
    details = [(field, str(form.model_fields[field].title)) for field, (_, form) in _PLACES.items()]
    return [{"key": key, "name": name} for key, name in (*core, *details, *((f"custom:{field['id']}", field["name"]) for field in custom))]


def _value(key: str, text: str, custom: dict[str, Row]) -> Any:
    """명단의 글을 아이 문서의 값으로 바꾼다. 맞지 않으면 BadValue."""
    if text.strip(" -.") == "":
        return None
    if key.startswith("new:"):
        return children.custom_value({"kind": "text"}, text)
    if key.startswith("custom:"):
        if key not in custom:
            raise BadValue("아이 문서에 없는 칸입니다.")
        day = roster_table.day_of(text) if custom[key]["kind"] == "date" else None
        return children.custom_value(custom[key], day.isoformat() if day else text)
    if key not in _PLACES:
        raise BadValue("아이 문서에 없는 칸입니다.")
    if key in _LISTS:
        value: Any = [] if text in ("없음", "무", "없습니다", "X", "x", "해당 없음") else re.split(r"[,/\n、]", text)
    elif key in ("birthday", "first_visit"):
        value = roster_table.day_of(text)
        if value is None:
            raise BadValue("태어난 해까지 적어 주세요. 예: 2017-03-02" if key == "birthday" else "연도, 월, 일을 모두 적어 주세요. 예: 2026-12-20")
    else:
        value = text
    try:
        return getattr(_PLACES[key][1].model_validate({key: value}), key)
    except ValidationError as error:
        raise BadValue(reason(error)) from None


def _said(value: Any) -> str:
    return ("없음" if not value else ", ".join(value)) if isinstance(value, list) else str(value)


def check(conn: Conn, church: Church, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """problems가 있는 줄은 등록할 수 없다. notes는 등록할 수 있지만 확인이 필요한 점이다.

    missing은 problems 중 화면에서 여러 줄을 한 번에 채울 수 있는 것, dropped는 아이 문서에 넣지 못하는 값이다.
    """
    rooms = {row["name"]: row["id"] for row in conn.execute("select id, name from classes")}
    known = {
        (row["name"], row["grade"])
        for row in conn.execute("select name, %s - first_grade_year + 1 as grade from students", (today().year,))
    }
    custom = {f"custom:{field['id']}": field for field in children.custom_fields(conn)}
    names = {field["key"]: field["name"] for field in _fields(list(custom.values()))}
    checked, seen = [], set()
    for row in rows:
        problems, notes, missing = [], [], []
        if not row["name"]:
            problems.append("이름이 없습니다.")
        elif len(row["name"]) > 40:
            problems.append("이름은 40자까지 입력할 수 있습니다.")
        if row["grade"] is None:
            missing.append("grade")
        if row["grade"] not in church.grades:
            problems.append(f"학년은 {church.grades[0]}에서 {church.grades[-1]} 사이의 숫자여야 합니다.")
        if row["class_name"] and row["class_name"] not in rooms:
            missing.append("class")
            problems.append(f"'{row['class_name']}' 반이 없습니다. 반을 먼저 만들어 주세요.")
        if row["consent_signed_on"] is None:
            missing.append("signed")
            problems.append("동의서 날짜가 없거나 날짜 형식이 다릅니다. 예: 2026-12-20")
        elif row["consent_signed_on"] > today():
            problems.append("동의서 날짜가 오늘보다 뒤입니다. 날짜를 확인해 주세요.")
        who = (row["name"], row["grade"])
        if who in known:
            notes.append("같은 학년에 같은 이름의 학생이 이미 있습니다.")
        elif who in seen:
            notes.append("이 파일에 같은 학년, 같은 이름이 한 번 더 있습니다.")
        seen.add(who)
        details, dropped = {}, []
        for key, text in row.get("details", {}).items():
            try:
                if (value := _value(key, text, custom)) is not None:
                    details[key] = _said(value)
            except BadValue as wrong:
                details[key] = text
                dropped.append({"key": key, "text": f"{names.get(key, key.removeprefix('new:'))} '{text}': {wrong}"})
        checked.append({**row, "class_id": rooms.get(row["class_name"]), "problems": problems, "missing": missing, "notes": notes, "details": details, "dropped": dropped})
    return checked


def add(conn: Conn, rows: list[dict[str, Any]], me: Teacher) -> list[int]:
    """check를 통과한 줄만 받는다. 형식이 달라 화면에 '넣지 않는 내용'으로 보여 준 것은 뺀다."""
    made: dict[str, str] = {}
    for key in dict.fromkeys(key for row in rows for key in row["details"] if key.startswith("new:")):
        field = conn.execute(
            "insert into child_fields (name, kind) values (%s, 'text') on conflict (name) do update set hidden = false returning id, kind", (key.removeprefix("new:"),)
        ).fetchone()
        assert field is not None
        if field["kind"] != "text":
            raise BadValue(f"'{key.removeprefix('new:')}' 칸이 이미 다른 종류로 있습니다. 파일을 다시 선택해 주세요.")
        made[key] = f"custom:{field['id']}"
    custom = {f"custom:{field['id']}": field for field in children.custom_fields(conn)}
    ids = []
    for row in rows:
        student = conn.execute(
            "insert into students (name, first_grade_year, consent_signed_on, class_id) values (%s, %s, %s, %s) returning id",
            (row["name"], today().year - row["grade"] + 1, row["consent_signed_on"], row["class_id"]),
        ).fetchone()
        assert student is not None
        ids.append(student["id"])
        wrong = {each["key"] for each in row["dropped"]}
        values = {made.get(key, key): _value(made.get(key, key), text, custom) for key, text in row["details"].items() if key not in wrong}
        if values:
            children.save(conn, student["id"], 0, _document(values), "엑셀 명단으로 등록", me)
    return ids


def _document(values: dict[str, Any]) -> children.ChildDocument:
    parts: dict[str, dict[str, Any]] = {section: {} for section in children.SECTIONS}
    for key, value in values.items():
        if not key.startswith("custom:"):
            parts[_PLACES[key][0]][key] = value
    own = {key.removeprefix("custom:"): value for key, value in values.items() if key.startswith("custom:")}
    return children.ChildDocument.model_validate({**parts, "custom": own})
