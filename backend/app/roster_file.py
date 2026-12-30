"""엑셀 명단. 파일을 읽어 줄마다 문제를 알려 주고, 저장은 사람이 확인한 뒤에 한다."""

import io
import re
import zipfile
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from app.config import Church
from app.db import Conn, Row
from app.deps import today
from app.forms import BadValue

NAME, GRADE, CLASS, SIGNED = COLUMNS = ("이름", "학년", "반", "동의서 날짜")
MAX_ROWS = 500
MAX_BYTES = 2 * 1024 * 1024
MAX_UNZIPPED = 30 * 1024 * 1024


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


def read(data: bytes) -> list[dict[str, Any]]:
    """파일의 줄을 그대로 읽는다. 내용이 맞는지는 check가 확인한다."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(file.file_size for file in archive.infolist()) > MAX_UNZIPPED:
                raise BadValue("파일이 너무 큽니다. 양식을 새로 내려받아 붙여 넣어 주세요.")
        sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        lines = list(sheet.iter_rows(max_row=MAX_ROWS + 2, max_col=20, values_only=True))
    except (OSError, KeyError, ValueError, IndexError, TypeError, zipfile.BadZipFile):
        raise BadValue("엑셀 파일(.xlsx)을 열 수 없습니다. 양식을 내려받아 다시 작성해 주세요.") from None
    header = [str(cell).strip() if cell is not None else "" for cell in lines[0]] if lines else []
    if missing := [column for column in COLUMNS if column not in header]:
        raise BadValue(f"첫 줄에 '{', '.join(missing)}' 칸이 없습니다. 양식을 내려받아 다시 작성해 주세요.")
    places = [header.index(column) for column in COLUMNS]
    rows = []
    for number, line in enumerate(lines[1:], start=2):
        name, grade, room, signed = (line[place] if place < len(line) else None for place in places)
        if any(value not in (None, "") for value in (name, grade, room, signed)):
            rows.append({"line": number, "name": _text(name), "grade": _grade(grade), "class_name": _text(room), "consent_signed_on": _day(signed)})
    if not rows:
        raise BadValue("입력한 학생이 없습니다.")
    if len(rows) > MAX_ROWS:
        raise BadValue(f"한 번에 {MAX_ROWS}명까지 등록이 가능합니다.")
    return rows


def check(conn: Conn, church: Church, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """problems가 있는 줄은 등록할 수 없다. notes는 등록할 수 있지만 확인이 필요한 점이다."""
    rooms = {row["name"]: row["id"] for row in conn.execute("select id, name from classes")}
    known = {
        (row["name"], row["grade"])
        for row in conn.execute("select name, %s - first_grade_year + 1 as grade from students", (today().year,))
    }
    checked, seen = [], set()
    for row in rows:
        problems, notes = [], []
        if not row["name"]:
            problems.append("이름이 없습니다.")
        elif len(row["name"]) > 40:
            problems.append("이름은 40자까지 입력이 가능합니다.")
        if row["grade"] not in church.grades:
            problems.append(f"학년은 {church.grades[0]}에서 {church.grades[-1]} 사이의 숫자여야 합니다.")
        if row["class_name"] and row["class_name"] not in rooms:
            problems.append(f"'{row['class_name']}' 반이 없습니다. 반을 먼저 만들어 주세요.")
        if row["consent_signed_on"] is None:
            problems.append("동의서 날짜가 없거나 날짜 형식이 다릅니다. 예: 2026-12-20")
        elif row["consent_signed_on"] > today():
            problems.append("동의서 날짜는 오늘까지만 입력이 가능합니다.")
        who = (row["name"], row["grade"])
        if who in known:
            notes.append("같은 학년에 같은 이름의 학생이 이미 있습니다.")
        elif who in seen:
            notes.append("이 파일에 같은 학년, 같은 이름이 한 번 더 있습니다.")
        seen.add(who)
        checked.append({**row, "class_id": rooms.get(row["class_name"]), "problems": problems, "notes": notes})
    return checked


def add(conn: Conn, rows: list[dict[str, Any]]) -> list[Row]:
    """check를 통과한 줄만 받는다."""
    return [
        row
        for each in rows
        for row in conn.execute(
            "insert into students (name, first_grade_year, consent_signed_on, class_id) values (%s, %s, %s, %s) returning id",
            (each["name"], today().year - each["grade"] + 1, each["consent_signed_on"], each["class_id"]),
        )
    ]


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _grade(value: Any) -> int | None:
    found = re.fullmatch(r"(\d{1,2})(?:\.0)?\s*(?:학년)?", _text(value))
    return int(found[1]) if found else None


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    found = re.fullmatch(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*[.일]?", _text(value))
    try:
        return date(*map(int, found.groups())) if found else None
    except ValueError:
        return None
