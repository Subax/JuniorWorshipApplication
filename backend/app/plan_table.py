"""연간 일정표를 일정으로 바꾼다. 붙여 넣은 글, 엑셀, AI가 그림에서 옮긴 칸이 모두 이 파일의 read()를 지난다.

표의 모양: '월'과 '일' 칸이 있고, 나머지 칸에 그날의 일정이 있다. '연중행사'처럼 한 달을 묶은 칸은 번호를 붙인 목록이다.
합쳐진 칸은 첫 줄에만 글이 있으므로, 비어 있는 '월'은 위의 달을 이어서 쓴다. 이상한 날짜는 추측하지 않고 이유와 함께 남긴다.
"""

import csv
import io
import re
import zipfile
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any, Literal

from openpyxl import load_workbook

from app.deps import today
from app.folders import SUNDAY
from app.forms import BadValue

Kind = Literal["season", "program", "event", "staff"]
MAX_ROWS = 500
MAX_COLUMNS = 15
MAX_BYTES = 2 * 1024 * 1024
MAX_UNZIPPED = 30 * 1024 * 1024
MAX_TITLE = 60
MAX_DAYS = 62
"""이보다 긴 기간은 날짜를 잘못 읽은 것으로 본다."""
EVERY_MONTH = 3
"""날짜 없이 이만큼 여러 달에 나오면 매달 반복되는 줄로 본다."""
WEEKDAYS = "월화수목금토일"
NOT_A_TABLE = "일정표를 찾지 못했습니다. '월'과 '일' 칸이 있는 표 전체를 선택해 복사하거나, 엑셀 파일로 올려 주세요."

Lines = list[list[str]]


@dataclass
class Plan:
    title: str
    kind: Kind
    starts_on: date
    ends_on: date
    dated: bool = True
    tentative: bool = False
    note: str = ""
    checks: list[str] = field(default_factory=list)
    """등록은 하지만 사람이 원본과 비교해 볼 점."""


@dataclass
class Table:
    year: int
    title: str
    plans: list[Plan] = field(default_factory=list)
    left_out: list[tuple[str, str]] = field(default_factory=list)
    """(표의 글, 등록하지 않은 이유)"""
    monthly: list[str] = field(default_factory=list)
    """날짜 없이 매달 반복되는 줄."""
    warning: str | None = None


class NoYear(Exception):
    """표에 연도가 없다. 사람에게 묻는다."""


# 칸으로 나누기


def split(text: str) -> Lines:
    """엑셀이나 한글에서 복사한 표. 칸은 탭으로 나뉘고, 줄이 바뀌는 칸은 따옴표로 묶인다."""
    try:
        return _trim([row for row in csv.reader(io.StringIO(text, newline=""), delimiter="\t")])
    except csv.Error:
        raise BadValue(NOT_A_TABLE) from None


def join(lines: Lines) -> str:
    out = io.StringIO()
    csv.writer(out, delimiter="\t", lineterminator="\n").writerows(lines)
    return out.getvalue()


def excel(data: bytes) -> Lines:
    """'월'과 '일' 칸이 있는 첫 시트를 읽는다."""
    if len(data) > MAX_BYTES:
        raise BadValue("2MB 이하의 엑셀 파일을 선택해 주세요.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(file.file_size for file in archive.infolist()) > MAX_UNZIPPED:
                raise BadValue("엑셀 파일이 너무 큽니다. 일정표 시트만 새 파일에 저장해 주세요.")
        sheets = [
            [[_cell(cell) for cell in row] for row in sheet.iter_rows(max_row=MAX_ROWS + 1, max_col=MAX_COLUMNS, values_only=True)]
            for sheet in load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets
        ]
    except (OSError, KeyError, ValueError, IndexError, TypeError, zipfile.BadZipFile):
        raise BadValue("엑셀 파일(.xlsx)을 열 수 없습니다. 엑셀에서 표를 복사해 붙여 넣어 주세요.") from None
    found = next((sheet for sheet in sheets if _header(sheet)), None)
    if found is None:
        raise BadValue(NOT_A_TABLE)
    return _trim(found)


def _cell(value: Any) -> str:
    if isinstance(value, datetime | date):
        return f"{value:%Y-%m-%d}"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return "" if value is None else str(value).strip()


def _trim(lines: Lines) -> Lines:
    if len(lines) > MAX_ROWS:
        raise BadValue(f"일정표는 {MAX_ROWS}줄까지 등록할 수 있습니다.")
    return [[cell.strip() for cell in line[:MAX_COLUMNS]] for line in lines if any(cell.strip() for cell in line)]


# 칸의 뜻


Role = Literal["month", "day", "season", "program", "event", "staff", "listed", "other"]
_ROLES: tuple[tuple[Role, str], ...] = (
    ("month", "월"), ("day", "일|일자|날짜|주일|월일|월/일"), ("other", "요일|비고|메모|참고|담당.*|장소"), ("season", "교회력|.*절기.*"),
    ("listed", "연중.*|월간.*|월별.*|주요.*"), ("staff", "교사.*"), ("event", ".*행사.*"),
)


_USUAL: list[Role] = ["month", "day", "season", "program", "listed"]


def _header(lines: Lines) -> tuple[int, list[Role]] | None:
    """(제목 줄의 위치, 칸마다의 뜻). 제목 줄 없이 '월, 일, 교회력, 교육활동, 연중행사'의 다섯 칸만 복사했으면 위치가 -1이다."""
    for at, line in enumerate(lines):
        roles: list[Role] = []
        for name in line:
            roles.append(_role(name, roles[-1] if roles else "other"))
        if "day" in roles and sum(cell != "" for cell in line) >= 3 and ("month" in roles or {"날짜", "일자"} & set(line)):
            return at, roles
    numbered = [line for line in lines if len(line) == len(_USUAL) and re.fullmatch(r"\d{1,2}", line[1])]
    return (-1, _USUAL) if numbered and len(numbered) == len(lines) and re.fullmatch(r"\d{1,2}", lines[0][0]) else None


def _role(name: str, left: Role) -> Role:
    plain = re.sub(r"\s", "", name)
    if not plain:  # 제목 칸이 옆으로 합쳐졌다.
        return left if left not in ("month", "day", "other") else "program"
    return next((role for role, pattern in _ROLES if re.fullmatch(pattern, plain)), "program")


_STAFF = re.compile(r"(?<![A-Za-z])M\.?\s?T\b|교사\s*(?:모임|회의|세미나|기도회|교육|수련회|워크숍)|기획팀|임원")
_EVENT = re.compile(r"수련회|캠프|소풍|체험|여행|운동회")
_SEASON = re.compile(r"연휴|주일$|절기|^설날$|^추석$")


def _kind(title: str, role: Role) -> Kind:
    if role == "season":
        return "season"
    if _STAFF.search(title):
        return "staff"
    if _EVENT.search(title):
        return "event"
    if role == "listed":
        return "season" if _SEASON.search(title) else "program"
    return role if role in ("staff", "event") else "program"


# 날짜


@dataclass(frozen=True)
class _Day:
    month: int | None
    day: int
    year: int | None = None


class _BadDate(Exception):
    pass


_ISO = re.compile(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*[일.]?")
_MONTH_DAY = re.compile(r"(\d{1,2})\s*[./월]\s*(\d{1,2})\s*[일.]?")
_DAY = re.compile(r"(\d{1,2})\s*일?")


def _days(text: str) -> tuple[_Day, _Day] | None:
    """'8/8-10', '1월 30일~2월 1일', '3' 같은 글. 날짜가 아니면 None."""
    text = re.sub(r"\s*[(\[]?[월화수목금토일]요일[)\]]?|\s*\([월화수목금토일]\)", "", text).strip()
    parts = [text] if _ISO.fullmatch(text) else re.split(r"\s*[~∼〜–—]\s*", text)
    if len(parts) == 1 and not _ISO.fullmatch(text):
        parts = re.split(r"\s*-\s*", text)
    found = [_day(part) for part in parts]
    if len(found) > 2 or None in found:
        return None
    first, last = found[0], found[-1]
    assert first is not None and last is not None
    return first, last if last.month else replace(last, month=first.month, year=first.year)


def _day(text: str) -> _Day | None:
    if match := _ISO.fullmatch(text):
        return _Day(int(match[2]), int(match[3]), int(match[1]))
    if match := _MONTH_DAY.fullmatch(text):
        return _Day(int(match[1]), int(match[2]))
    if match := _DAY.fullmatch(text):
        return _Day(None, int(match[1]))
    return None


def _dates(days: tuple[_Day, _Day], year: int, month: int | None) -> tuple[date, date]:
    first, last = (_date(day, year, month) for day in days)
    if last < first and last.month < first.month:  # 12/30-1/2
        last = last.replace(year=last.year + 1)
    if last < first:
        raise _BadDate("끝나는 날이 시작하는 날보다 빠릅니다.")
    if (last - first).days > MAX_DAYS:
        raise _BadDate("기간이 두 달보다 깁니다.")
    return first, last


def _date(day: _Day, year: int, month: int | None) -> date:
    if day.year not in (None, year):
        raise _BadDate(f"표의 연도({year}년)와 다른 날짜입니다.")
    at = day.month or month
    if at is None:
        raise _BadDate("몇 월의 일정인지 알 수 없습니다.")
    try:
        return date(year, at, day.day)
    except ValueError:
        raise _BadDate(f"{at}월 {day.day}일은 달력에 없는 날짜입니다.") from None


def _said(day: date) -> str:
    return f"{day.month}월 {day.day}일"


# 칸 안의 글


@dataclass
class _Entry:
    """칸 안의 일정 하나."""

    text: str
    title: str
    note: str = ""
    tentative: bool = False
    days: tuple[_Day, _Day] | None = None
    role: Role = "program"
    unsure: bool = False


def _entries(cell: str, role: Role, unsure: bool) -> list[_Entry]:
    """번호, 줄 바꿈, 빗금(앞뒤에 빈칸)으로 나눈다. '학년별/반별'과 '8/8'의 빗금은 나누지 않는다."""
    parts = re.split(r"(?:^|\s)\d{1,2}\)\s*|(?:^|\n)\d{1,2}\.\s+|\n|\s/\s*|/\s", cell)
    found = [re.sub(r"^[*\-•·※]\s*|^/\s*|\s*/$", "", " ".join(part.split())) for part in parts]
    return [_entry(text, role, unsure) for text in found if text]


def _entry(text: str, role: Role, unsure: bool) -> _Entry:
    entry, title = _Entry(text, text, role=role, unsure=unsure), text
    for match in re.finditer(r"\(([^()]*(?:\([^()]*\)[^()]*)*)\)", text):
        inside = match[1].strip()
        plain = re.sub(r"\s*(?:추가\s*)?(?:예정|미정)\s*", "", inside)
        days = _days(plain) if re.search(r"[./월일]", plain) else None
        if plain != inside:
            entry.tentative = True
        if days:
            entry.days = days
        elif plain and match.end() == len(text.rstrip()):
            entry.note = inside
        elif plain:
            continue
        title = title.replace(match[0], " ", 1)
    tail = re.search(r"\s(\d{1,2}\s*[/월]\s*\d{1,2}\s*일?(?:\s*[-~]\s*(?:\d{1,2}\s*[/월]\s*)?\d{1,2}\s*일?)?)\s*(?:예정)?$", title)
    if tail and not entry.days:
        entry.days = _days(tail[1])
        title = title.replace(tail[1], " ", 1)
    if re.search(r"\s예정$", title.rstrip()):
        entry.tentative, title = True, title.rstrip()[:-2]
    entry.title = " ".join(title.split()) or text
    return entry


def same(title: str) -> str:
    """같은 제목인지 비교할 때 쓰는 글. 빈칸과 점의 차이는 보지 않는다."""
    return re.sub(r"[\s.,·]", "", title).casefold()


# 표 읽기


@dataclass
class _Found:
    entry: _Entry
    plan: Plan


def year_in(text: str) -> int | None:
    """제목이나 파일 이름의 연도. 올해와 동떨어진 숫자는 잘못 읽은 것으로 보고 쓰지 않는다."""
    years = [int(year) for year in re.findall(r"(?<!\d)(20\d\d)(?!\d)", text)]
    return next((year for year in years if today().year - 1 <= year <= today().year + 2), None)


def read(lines: Lines, year: int | None = None, name: str = "", unsure: Collection[int] = ()) -> Table:
    """unsure는 글자를 정확히 읽지 못한 줄의 번호. 0부터 센다."""
    header = _header(lines)
    if header is None:
        raise BadValue(NOT_A_TABLE)
    at, roles = header
    above = [" ".join(cell for cell in line if cell) for line in lines[: max(at, 0)]]
    year = year or year_in(" ".join(above)) or year_in(name)
    if year is None:
        raise NoYear
    table = Table(year, next((" ".join(line.split())[:100] for line in above if line), f"{year}년 일정표"))
    reader = _Reader(table)
    month: int | None = None
    for number, line in enumerate(lines[at + 1 :], start=at + 1):
        if at >= 0 and line == lines[at]:  # 쪽마다 되풀이되는 제목 줄
            continue
        month = reader.row(dict(enumerate(line)), roles, month, number in unsure)
    for index, role in enumerate(roles):
        if role == "other" and lines[at][index] != "요일" and any(line[index:] and line[index] for line in lines[at + 1 :]):
            table.left_out.append((f"'{lines[at][index]}' 칸", "일정이 아닌 칸이라 읽지 않았습니다."))
    return reader.finish()


class _Reader:
    def __init__(self, table: Table) -> None:
        self._table = table
        self._days: dict[int, list[_Found]] = {}
        """달마다의, 날짜가 있는 줄의 일정."""
        self._listed: dict[int, list[_Entry]] = {}
        """달마다의, 한 달을 묶은 칸과 날짜가 없는 줄의 일정."""
        self._rows: list[date] = []
        self._not_sunday: list[Plan] = []

    def row(self, line: dict[int, str], roles: list[Role], month: int | None, unsure: bool) -> int | None:
        """줄 하나를 읽고, 이 줄의 달을 돌려준다."""

        def text(role: Role) -> str:
            return next((line.get(index, "") for index, each in enumerate(roles) if each == role), "")

        if match := re.fullmatch(r"(\d{1,2})\s*월?", text("month")):
            month = int(match[1])
        days = _days(text("day")) if text("day") else None
        if days and days[0].month:
            month = days[0].month
        entries = [entry for index, role in enumerate(roles) if role not in ("month", "day", "other") for entry in _entries(line.get(index, ""), role, unsure)]
        on: tuple[date, date] | None = None
        problem = f"날짜를 읽을 수 없습니다: {text('day')}" if text("day") and not days else ""
        try:
            on = _dates(days, self._table.year, month) if days else None
        except _BadDate as reason:
            problem = str(reason)
        if on:
            self._rows.append(on[0])
        for entry in entries:
            if month is None or not 1 <= month <= 12:
                self._leave(entry, problem or "몇 월의 일정인지 알 수 없습니다.")
            elif entry.role == "listed" or not (text("day") or entry.days):
                self._listed.setdefault(month, []).append(entry)
            elif problem and not entry.days:
                self._leave(entry, problem)
            else:
                self._place(entry, month, on)
        return month

    def _place(self, entry: _Entry, month: int, row: tuple[date, date] | None) -> None:
        own = self._own(entry, month)
        if entry.days and own is None:
            return
        on = own or row
        assert on is not None
        plan = self._plan(entry, on)
        if own and row and not own[0] <= row[0] <= own[1]:
            plan.checks.append(f"표의 줄은 {_said(row[0])}, 괄호 안은 {_said(own[0])}입니다. 괄호 안의 날짜로 등록했습니다.")
        if own is None and on[0].weekday() != SUNDAY:
            self._not_sunday.append(plan)
        self._days.setdefault(month, []).append(_Found(entry, plan))

    def _own(self, entry: _Entry, month: int) -> tuple[date, date] | None:
        try:
            return _dates(entry.days, self._table.year, month) if entry.days else None
        except _BadDate as reason:
            self._leave(entry, str(reason))
            return None

    def _plan(self, entry: _Entry, on: tuple[date, date], dated: bool = True) -> Plan:
        title, note, checks = entry.title, entry.note, []
        if len(title) > MAX_TITLE:
            title, note = f"{title[: MAX_TITLE - 1]}…", entry.text[:200]
            checks.append("제목이 길어 줄였습니다. 전체 글은 메모에 있습니다.")
        if entry.unsure:
            checks.append("글자를 정확히 읽지 못했습니다. 원본과 비교해 주세요.")
        if "[이름]" in title + note:
            checks.append("사람 이름으로 보이는 글자를 가렸습니다. 제목을 확인해 주세요.")
        return Plan(title, _kind(title, entry.role), *on, dated=dated, tentative=entry.tentative, note=note[:200], checks=checks)

    def _leave(self, entry: _Entry, why: str) -> None:
        self._table.left_out.append((entry.text, why))

    # 한 달을 묶은 칸과 맞추기

    def finish(self) -> Table:
        table = self._table
        months: dict[str, set[int]] = {}
        for month, entries in self._listed.items():
            for entry in entries:
                months.setdefault(same(entry.title), set()).add(month)
        for month in sorted({*self._days, *self._listed}):
            days, listed = self._days.setdefault(month, []), self._listed.get(month, [])
            self._join_notes(days, listed)
            added = [found for entry in listed for found in self._match(entry, month, days, listed, len(months[same(entry.title)]) >= EVERY_MONTH)]
            table.plans += [found.plan for found in (*days, *added)]
        off = {plan.starts_on for plan in self._not_sunday}
        if len(self._rows) >= 3 and sum(day.weekday() != SUNDAY for day in self._rows) * 2 > len(self._rows):
            table.warning = f"표의 날짜 대부분이 주일이 아닙니다. 표가 {table.year}년이 맞는지 확인해 주세요."
        elif off:
            for plan in self._not_sunday:
                plan.checks.append(f"{_said(plan.starts_on)}은 {WEEKDAYS[plan.starts_on.weekday()]}요일입니다. 날짜가 맞는지 확인해 주세요.")
        table.plans = list({(same(plan.title), plan.starts_on, plan.ends_on, plan.dated): plan for plan in reversed(table.plans)}.values())
        table.plans.sort(key=lambda plan: (plan.starts_on, plan.ends_on))
        if not table.plans and not table.left_out:
            raise BadValue("일정표에서 등록할 일정을 찾지 못했습니다. 표 전체를 선택했는지 확인해 주세요.")
        return table

    def _join_notes(self, days: list[_Found], listed: list[_Entry]) -> None:
        """'드림 페스티벌 1 / 키즈워십'을 묶은 칸의 '드림 페스티벌 1(키즈워십)'처럼 한 일정으로 합친다."""
        for entry in listed:
            if not entry.note:
                continue
            for found in [each for each in days if same(each.plan.title) == same(entry.title) and not each.plan.note]:
                parts = [each for each in days if same(each.plan.title) == same(entry.note) and each.plan.starts_on == found.plan.starts_on]
                found.plan.note = entry.note
                for part in parts:
                    days.remove(part)

    def _match(self, entry: _Entry, month: int, days: list[_Found], listed: list[_Entry], repeated: bool) -> list[_Found]:
        """묶은 칸의 한 줄. 이미 날짜가 있는 일정이면 합치고, 없으면 새 일정으로 돌려준다."""
        known = [found for found in days if same(found.plan.title) == same(entry.title)]
        own = self._own(entry, month)
        if entry.days and own is None:
            return []
        if known:
            for found in known:
                found.plan.tentative |= entry.tentative
                if own and own != (found.plan.starts_on, found.plan.ends_on):
                    found.plan.checks.append(f"표의 두 칸이 다릅니다. 다른 칸에는 {_said(own[0])}부터 {_said(own[1])}까지로 적혀 있습니다.")
            return []
        if own:
            return [_Found(entry, self._plan(entry, own))]
        names = {same(each.title) for each in listed}
        for found in days:
            short, longer = same(found.plan.title), same(entry.title)
            rest = longer.removeprefix(short)
            if found.plan.kind != "season" and len(short) >= 3 and rest != longer and not rest[0].isdigit() and short not in names:
                found.plan.title = entry.title[:MAX_TITLE]  # '신입생 환영'의 정식 이름
                return []
        if _all_known(entry.title, {same(found.plan.title) for found in days}):
            return []
        if repeated:
            if entry.text not in self._table.monthly and not self._has_dates(entry.title):
                self._table.monthly.append(entry.text)
            return []
        plan = self._plan(entry, (date(self._table.year, month, 1),) * 2, dated=False)
        if not entry.tentative:
            plan.checks.append("표에 날짜가 없습니다.")
        return [_Found(entry, plan)]

    def _has_dates(self, title: str) -> bool:
        return any(same(found.plan.title) == same(title) for days in self._days.values() for found in days)


def _all_known(title: str, names: set[str]) -> bool:
    """'고난주간, 부활절 프로그램'처럼 여러 일정을 한 줄에 적었고 모두 이미 있는지."""
    parts = [part.strip() for part in title.split(",")]
    last = parts[-1].split()[-1]
    return len(parts) > 1 and all(same(part) in names or same(f"{part} {last}") in names for part in parts)
