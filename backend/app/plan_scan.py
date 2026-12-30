"""올린 파일에서 일정표의 칸을 꺼낸다. 엑셀은 앱이 읽고, 그림과 PDF는 AI가 칸 그대로 옮긴다.

AI는 옮겨 적기만 하고, 날짜와 종류는 plan_table이 정한다. 파일은 저장하지 않는다.
"""

from typing import Annotated

from pydantic import Field

from app import ai, plan_table
from app.forms import BadValue, Form
from app.plan_table import MAX_COLUMNS, MAX_ROWS, Lines

MAX_FILES = 4
MAX_BYTES = 10 * 1024 * 1024


class ScanRow(Form):
    cells: Annotated[list[str], Field(max_length=MAX_COLUMNS)]
    unsure: bool


class Scan(Form):
    title: str
    columns: Annotated[list[str], Field(max_length=MAX_COLUMNS)]
    rows: Annotated[list[ScanRow], Field(max_length=MAX_ROWS)]


def is_excel(name: str, data: bytes) -> bool:
    if name.lower().endswith((".hwp", ".hwpx")):
        raise BadValue("한글 파일은 바로 읽을 수 없습니다. 한글에서 표를 복사해 붙여 넣거나, PDF로 저장해 올려 주세요.")
    if name.lower().endswith(".xls"):
        raise BadValue("이전 형식의 엑셀 파일입니다. 엑셀에서 .xlsx로 저장하거나, 표를 복사해 붙여 넣어 주세요.")
    return data.startswith(b"PK") or name.lower().endswith(".xlsx")


def read(desk: ai.Desk, files: list[tuple[str, bytes]]) -> tuple[Lines, list[int]]:
    """그림과 PDF를 읽는다. (표의 칸, 정확히 읽지 못한 줄의 번호)"""
    papers = tuple(ai.Paper.pdf(data) if data.startswith(b"%PDF") or name.lower().endswith(".pdf") else ai.Paper.image(data) for name, data in files)
    found = ai.ask(desk, "calendar_table", [ai.Material("파일", f"연간 일정표 {len(papers)}개")], Scan, papers).value
    lines = [[found.title]] if found.title else []
    lines.append(found.columns)
    unsure = []
    for row in found.rows:
        if any(row.cells):
            if row.unsure:
                unsure.append(len(lines))
            lines.append(row.cells)
    return plan_table.split(plan_table.join(lines)), unsure
