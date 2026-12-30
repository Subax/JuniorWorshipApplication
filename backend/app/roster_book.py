"""명단 파일을 시트마다의 칸으로 읽는다. 엑셀(.xlsx)과 csv만 받고, 메모와 숨긴 시트는 읽지 않는다."""

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import range_boundaries

from app.forms import BadValue

MAX_BYTES = 2 * 1024 * 1024
MAX_UNZIPPED = 30 * 1024 * 1024
MAX_PAGES = 30
MAX_LINES = 1000
MAX_SCANNED = 20_000
"""서식만 있는 빈 줄이 길게 이어진 파일도 여기까지만 확인한다."""
MAX_COLUMNS = 40
MAX_MERGED = 5000
_MERGED = re.compile(rb'<(?:\w+:)?mergeCell\b[^>]*?\bref="([A-Z]+\d+:[A-Z]+\d+)"')

TOO_LONG = f"시트 하나에 {MAX_LINES:,}줄까지 읽을 수 있습니다. 명단만 새 파일에 붙여 넣어 주세요."


@dataclass
class Page:
    """시트 하나. 줄과 칸의 번호는 엑셀처럼 1부터 센다."""

    title: str
    lines: list[list[Any]]
    copies: set[tuple[int, int]] = field(default_factory=set)
    """합친 칸에서 첫 칸이 아닌 자리. 첫 칸의 값을 채워 두었다."""

    @property
    def width(self) -> int:
        return max(map(len, self.lines), default=0)

    def cell(self, line: int, at: int) -> Any:
        row = self.lines[line - 1] if 0 < line <= len(self.lines) else []
        return row[at - 1] if 0 < at <= len(row) else None

    def own(self, line: int) -> list[tuple[int, Any]]:
        """그 줄에 실제로 적은 칸의 (번호, 값). 빈칸과 합친 칸의 나머지는 없다."""
        row = self.lines[line - 1] if 0 < line <= len(self.lines) else []
        return [(at, value) for at, value in enumerate(row, start=1) if value is not None and (line, at) not in self.copies]


def read(name: str, data: bytes) -> list[Page]:
    if name.lower().endswith((".hwp", ".hwpx")):
        raise BadValue("한글 파일은 읽을 수 없습니다. 표를 엑셀에 붙여 넣고 .xlsx로 저장해 주세요.")
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise BadValue("이전 형식의 엑셀 파일이거나 암호가 걸려 있습니다. 엑셀에서 암호 없이 .xlsx로 저장해 주세요.")
    pages = _excel(data) if not name.lower().endswith(".csv") else [Page("", _csv(data))]
    for page in pages:
        _trim(page)
    pages = [page for page in pages if page.lines]
    if not pages:
        raise BadValue("입력한 학생이 없습니다.")
    return pages


def _excel(data: bytes) -> list[Page]:
    pages = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(file.file_size for file in archive.infolist()) > MAX_UNZIPPED:
                raise BadValue("파일이 너무 큽니다. 명단만 새 파일에 붙여 넣어 주세요.")
            for sheet in load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[:MAX_PAGES]:
                if sheet.sheet_state != "visible":
                    continue
                rows = []
                for line, row in enumerate(sheet.iter_rows(max_row=MAX_SCANNED, max_col=MAX_COLUMNS, values_only=True), start=1):
                    if line <= MAX_LINES:
                        rows.append(list(row))
                    elif any(cell not in (None, "") for cell in row):
                        raise BadValue(TOO_LONG)
                page = Page(str(sheet.title), rows)
                # 읽기 전용으로 열면 합친 칸을 알려 주지 않으므로 파일에서 찾는다.
                _spread(page, [found.decode() for found in _MERGED.findall(archive.read(sheet._worksheet_path))[:MAX_MERGED]])
                pages.append(page)
    except (OSError, KeyError, ValueError, IndexError, TypeError, AttributeError, zipfile.BadZipFile):
        raise BadValue("엑셀 파일(.xlsx)을 열 수 없습니다. 엑셀에서 다시 저장하거나 양식을 내려받아 작성해 주세요.") from None
    return pages


def _spread(page: Page, ranges: list[str]) -> None:
    for each in ranges:
        left, top, right, bottom = range_boundaries(each)
        value = page.cell(top, left)
        if value in (None, ""):
            continue
        for line in range(top, min(bottom, len(page.lines)) + 1):
            row = page.lines[line - 1]
            row += [None] * (min(right, MAX_COLUMNS) - len(row))
            for at in range(left, min(right, MAX_COLUMNS) + 1):
                if (line, at) != (top, left):
                    row[at - 1] = value
                    page.copies.add((line, at))


def _csv(data: bytes) -> list[list[Any]]:
    """엑셀에서 저장한 csv는 UTF-8이거나 한국어 윈도우의 글자(cp949)이다."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp949")
        except UnicodeDecodeError:
            raise BadValue("csv 파일의 글자를 읽을 수 없습니다. 엑셀에서 .xlsx로 저장해 주세요.") from None
    first = text.split("\n", 1)[0]
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=max(",\t;", key=first.count)))
    except csv.Error:
        raise BadValue("csv 파일을 읽을 수 없습니다. 엑셀에서 .xlsx로 저장해 주세요.") from None
    if len(rows) > MAX_LINES:
        raise BadValue(TOO_LONG)
    return [list(row[:MAX_COLUMNS]) for row in rows]


def _trim(page: Page) -> None:
    """빈 글자는 빈칸으로 보고, 끝의 빈 줄을 없앤다."""
    page.lines = [[None if isinstance(cell, str) and not cell.strip() else cell for cell in row] for row in page.lines]
    for row in page.lines:
        while row and row[-1] is None:
            row.pop()
    while page.lines and not page.lines[-1]:
        page.lines.pop()
