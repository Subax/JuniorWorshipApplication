"""은행에서 받은 거래 내역 파일(엑셀, CSV). 읽은 뒤 저장하지 않는다. 열은 자동으로 찾고 사람이 고칠 수 있다."""

import csv
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from openpyxl import load_workbook

from app.bank_alert import MAX_AMOUNT
from app.forms import BadValue, Form
from app.sources import KST

MAX_BYTES = 5 * 1024 * 1024
MAX_UNZIPPED = 50 * 1024 * 1024
MAX_ROWS = 5000
HEADER_WITHIN = 30
"""은행 파일은 표 위에 계좌와 조회 기간이 먼저 나온다."""

NAMES = {
    "day": ("거래일시", "거래일자", "거래날짜", "거래일", "일시", "날짜", "일자"),
    "clock": ("거래시간", "거래시각", "시간", "시각"),
    "amount": ("입금액", "입금금액", "입금", "맡기신금액", "거래금액", "금액"),
    "payer": ("입금자명", "입금자", "보낸분/받는분", "보낸분", "의뢰인/수취인", "의뢰인", "기재내용", "거래내용", "내용", "적요"),
}
"""앞에 있는 이름을 먼저 찾는다."""


class Columns(Form):
    """열의 번호. 0부터 센다."""

    day: int
    clock: int | None = None
    amount: int
    payer: int


@dataclass(frozen=True)
class Line:
    paid_at: datetime
    has_time: bool
    amount: int
    payer: str


@dataclass(frozen=True)
class Sheet:
    names: list[str]
    rows: list[list[Any]]

    def guess(self) -> dict[str, int | None]:
        plain = [re.sub(r"\(.*?\)|\s", "", name) for name in self.names]
        return {field: next((plain.index(name) for name in names if name in plain), None) for field, names in NAMES.items()}

    def columns(self) -> list[dict[str, Any]]:
        """고르는 화면에 보여 줄 열. 잔액과 계좌번호 열은 견본을 보내지 않는다."""
        return [
            {
                "index": index, "name": name,
                "samples": [] if re.search("잔액|계좌", name) else [_text(row[index]) for row in self.rows[:3] if index < len(row)],
            }
            for index, name in enumerate(self.names) if name
        ]


def read(data: bytes) -> Sheet:
    if len(data) > MAX_BYTES:
        raise BadValue("5MB 이하의 파일이 필요합니다. 기간을 줄여 다시 내려받아 주세요.")
    lines = _excel(data) if data[:2] == b"PK" else _csv(data)
    known = {name for names in NAMES.values() for name in names}
    for number, line in enumerate(lines[:HEADER_WITHIN]):
        names = [_text(cell) for cell in line]
        if sum(re.sub(r"\(.*?\)|\s", "", name) in known for name in names) >= 2:
            return Sheet(names, [row for row in lines[number + 1 :] if any(cell not in (None, "") for cell in row)])
    raise BadValue("거래 내역의 제목 줄을 찾지 못했습니다. 은행에서 받은 파일을 그대로 올려 주세요.")


def deposits(sheet: Sheet, columns: Columns) -> tuple[list[Line], int]:
    """입금 줄과, 읽지 못한 줄의 수. 출금 줄은 세지 않는다."""
    found, unread = [], 0
    for row in sheet.rows:
        def cell(index: int | None, row: list[Any] = row) -> Any:
            return row[index] if index is not None and 0 <= index < len(row) else None

        amount = _amount(cell(columns.amount))
        if amount is None or amount <= 0 or _is_outgoing(sheet.names, row):
            continue
        when, payer = _when(cell(columns.day), cell(columns.clock)), " ".join(_text(cell(columns.payer)).split())[:40]
        if when is None or not payer or amount > MAX_AMOUNT or re.search(r"\d{7,}", payer):
            unread += 1
            continue
        found.append(Line(when[0], when[1], amount, payer))
    return found, unread


def _excel(data: bytes) -> list[list[Any]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(file.file_size for file in archive.infolist()) > MAX_UNZIPPED:
                raise BadValue("파일이 너무 큽니다. 기간을 줄여 다시 내려받아 주세요.")
        sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        sheet.reset_dimensions()  # 은행 파일은 표의 크기가 잘못 적힌 경우가 있다.
        return _limited([list(row) for row in sheet.iter_rows(max_row=MAX_ROWS + HEADER_WITHIN + 1, max_col=30, values_only=True)])
    except (OSError, KeyError, ValueError, IndexError, TypeError, AttributeError, zipfile.BadZipFile):
        raise BadValue("엑셀 파일을 열 수 없습니다. 비밀번호가 있으면 해제하고 다시 저장해 주세요.") from None


def _csv(data: bytes) -> list[list[Any]]:
    for encoding in ("utf-8-sig", "cp949"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise BadValue("파일을 열 수 없습니다. 엑셀에서 '.xlsx' 형식으로 다시 저장해 주세요.")
    try:
        return _limited([list(row[:30]) for row in csv.reader(io.StringIO(text), delimiter="\t" if "\t" in text[:2000] else ",")])
    except csv.Error:
        raise BadValue("CSV 파일을 읽을 수 없습니다. 엑셀에서 '.xlsx' 형식으로 다시 저장해 주세요.") from None


def _limited(lines: list[list[Any]]) -> list[list[Any]]:
    if len(lines) > MAX_ROWS + HEADER_WITHIN:
        raise BadValue(f"한 번에 {MAX_ROWS}줄까지 등록이 가능합니다. 기간을 줄여 다시 내려받아 주세요.")
    return lines


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _amount(value: Any) -> int | None:
    found = re.fullmatch(r"([+-]?)(\d[\d,]*)(?:\.0+)?\s*원?", _text(value))
    return int(found[1] + found[2].replace(",", "")) if found else None


def _is_outgoing(names: list[str], row: list[Any]) -> bool:
    """입금과 출금이 한 열에 있는 파일은 '구분' 열로 가린다."""
    return any(name.replace(" ", "") in ("구분", "거래구분", "입출금구분") and "출금" in _text(cell) for name, cell in zip(names, row, strict=False))


def _when(day: Any, clock: Any) -> tuple[datetime, bool] | None:
    if isinstance(day, datetime):
        at, has_time = day, clock is None and (day.hour, day.minute, day.second) != (0, 0, 0)
    elif isinstance(day, date):
        at, has_time = datetime.combine(day, time()), False
    else:
        numbers = re.fullmatch(r"(\d{4})\D{0,2}(\d{1,2})\D{0,2}(\d{1,2})\D*(?:(\d{1,2}):?(\d{2}):?(\d{2})?)?\D*", _text(day))
        if numbers is None:
            return None
        parts = [int(part) for part in numbers.groups() if part is not None]
        try:
            at, has_time = datetime(*parts), len(parts) > 3  # type: ignore[arg-type]
        except ValueError:
            return None
    if not has_time and clock is not None:
        if isinstance(clock, datetime):
            clock = clock.time()
        if not isinstance(clock, time):
            found = re.fullmatch(r"(\d{1,2}):?(\d{2}):?(\d{2})?", _text(clock))
            try:
                clock = time(int(found[1]), int(found[2]), int(found[3] or 0)) if found else None
            except ValueError:
                clock = None
        if clock is not None:
            at, has_time = datetime.combine(at.date(), clock), True
    return at.replace(tzinfo=KST), has_time
