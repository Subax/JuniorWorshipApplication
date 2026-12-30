"""명단의 어느 줄과 칸을 읽을지 정한 '표'와, 그대로 학생을 읽는 일. 표는 양식, AI, 아래의 규칙, 사람이 정한다."""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Annotated, Any, Literal, get_args

from pydantic import Field

from app.forms import BadValue, Form
from app.privacy import clean
from app.roster_book import Page
from app.roster_shape import is_heading

MAX_STUDENTS = 500
MAX_LEFT = 50
NAME, GRADE, CLASS, SIGNED = COLUMNS = ("이름", "학년", "반", "동의서 날짜")

Core = Literal["name", "grade", "class", "grade_class", "signed"]
Detail = Literal[
    "birthday", "guardian", "phone", "siblings", "likes", "allergies", "health_note", "going_home", "emergency_contacts", "pickup_people",
    "first_visit", "baptism", "memorized", "favorite_song",
]
"""아이 문서의 양식(children.py)에 있는 칸."""
From = Literal["column", "label", "sheet", "none"]
CORE: tuple[str, ...] = get_args(Core)
DETAILS: tuple[str, ...] = get_args(Detail)


class Column(Form):
    at: Annotated[int, Field(ge=1)]
    means: Annotated[str, Field(max_length=60)] = "other"
    """Core, Detail, custom:번호(이 교회가 추가한 칸), new(새 칸으로 추가), other(읽지 않음)."""
    unsure: bool = False


class Table(Form):
    sheet: Annotated[int, Field(ge=1)]
    header: Annotated[int, Field(ge=0)] = 0
    """칸 제목이 있는 마지막 줄. 없으면 0."""
    first: int
    last: int
    label: Annotated[int, Field(ge=0)] = 0
    """반이나 학년을 적은 줄. 없으면 0."""
    class_from: From = "none"
    grade_from: From = "none"
    columns: Annotated[list[Column], Field(max_length=60)]

    def at(self, means: str) -> list[int]:
        return [column.at for column in self.columns if column.means == means]


@dataclass
class Student:
    line: int
    where: str
    name: str = ""
    grade: int | None = None
    class_name: str = ""
    consent_signed_on: date | None = None
    details: dict[str, str] = field(default_factory=dict)
    unsure: list[str] = field(default_factory=list)
    """확신이 낮은 칸."""
    hints: list[str] = field(default_factory=list)
    sheet: int = 1


# 값 읽기


def text_of(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime | date):
        return f"{value:%Y-%m-%d}"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(clean(str(value)).split())


def grade_of(value: Any) -> int | None:
    """'3', '3학년', '초3', '3학년 2반', '3-2'의 학년. 중학교와 고등학교의 학년은 초등학교 학년으로 읽지 않는다."""
    if isinstance(value, datetime | date):  # 엑셀이 '3-2'를 3월 2일로 바꾼 칸
        return value.month
    plain = text_of(value).replace(" ", "")
    if re.match(r"(?:중|고)(?:등|학교|\d)", plain):
        return None
    found = re.fullmatch(r"(\d{1,2})(?:\.0)?", plain) or re.search(r"(?<!\d)(\d{1,2})학년(?!도)", plain) or re.match(r"초(?:등|등학교)?(\d)(?!\d)", plain)
    found = found or re.fullmatch(r"(\d)[-/.](?:\d{1,2}|[가-힣]+)반?", plain)
    return int(found[1]) if found else None


def day_of(value: Any) -> date | None:
    """연월일이 모두 있는 날짜. 두 자리 연도는 2000년대로 본다."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = re.sub(r"\s*\([월화수목금토일]\)$|생$", "", text_of(value))
    found = re.fullmatch(r"(\d{4}|\d{2})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*[.일]?", text) or re.fullmatch(r"(\d{4}|\d{2})(\d{2})(\d{2})", text)
    try:
        return date(int(found[1]) + (2000 if len(found[1]) == 2 else 0), int(found[2]), int(found[3])) if found else None
    except ValueError:
        return None


_MOBILE = re.compile(r"(?<!\d)01[016789][-.\s)/]{0,3}\d{3,4}[-.\s/]{0,3}\d{4}(?!\d)")


def called_phones(value: Any) -> list[tuple[str, str]]:
    """휴대폰 번호와 그 앞에 적힌 말. '어머니 010-0000-0000, 아버지 010-0000-0000'. 엑셀이 숫자로 바꾸며 없앤 맨 앞의 0을 되돌린다."""
    text = text_of(value)
    if re.fullmatch(r"1[016789]\d{7,8}", text):
        text = f"0{text}"
    found, end = [], 0
    for match in _MOBILE.finditer(text):
        said = re.findall(r"[가-힣]+", text[end : match.start()])
        digits = re.sub(r"\D", "", match[0])
        found.append((said[-1] if said else "", f"{digits[:3]}-{digits[3:-4]}-{digits[-4:]}"))
        end = match.end()
    return found


def phones_of(value: Any) -> list[str]:
    return [phone for _, phone in called_phones(value)]


_ROOM = re.compile(r"(?:\d{1,2}\s*학년\s*)?\d{1,2}\s*반|[가-힣A-Za-z0-9]+반(?![가-힣])")
_NOT_ROOMS = ("일반", "전반", "후반", "초반", "중반", "기반", "절반", "동반", "위반")


def room_of(text: str, rooms: list[str], grade: int | None = None) -> str:
    """앱에 있는 반이면 그 반의 이름, 아니면 적힌 그대로. '사랑'은 '사랑반', 3학년의 '2'는 '3학년 2반'이나 '3-2'와 같은 반으로 본다."""
    plain = _flat(text)
    if not plain:
        return ""
    number = re.fullmatch(r"(?:\d{1,2}학년|\d{1,2}[-/.])?(\d{1,2})반?", plain)
    names = [plain, f"{plain}반", plain.removesuffix("반")]
    if number:
        names = [*([f"{grade}학년{number[1]}반", f"{grade}-{number[1]}"] if grade else []), *names, f"{number[1]}반"]
    known = {_flat(room): room for room in rooms}
    if found := next((known[name] for name in names if name in known), None):
        return found
    if number and grade:
        return f"{grade}학년 {number[1]}반"
    bare = re.sub(r"^(?:(?:초등학교|초등|초)\s*\d(?:\s*학년)?|\d{1,2}\s*학년)\s*", "", text)
    return room_of(bare, rooms) if bare and bare != text else f"{plain}반" if number and not plain.endswith("반") else text


def room_in(text: str, rooms: list[str]) -> str:
    """'2026년 사랑반 명단'처럼 다른 말과 함께 적힌 반."""
    plain = _flat(text)
    if found := next((room for room in sorted(rooms, key=len, reverse=True) if _flat(room) in plain), None):
        return found
    return next((" ".join(each.split()) for each in _ROOM.findall(text_of(text)) if each not in _NOT_ROOMS), "")


def _flat(text: str) -> str:
    return re.sub(r"\s", "", clean(text))


# 칸 제목과 값으로 뜻 짐작하기

_FAMILY = r"보호자|학부모|부모님?|아버지|어머니|아빠|엄마|부|모"
_PHONE = r"연락처|전화(?:번호)?|휴대폰(?:번호)?|핸드폰(?:번호)?|휴대전화|phone|hp|mobile|tel"
_TITLES: tuple[tuple[str, str], ...] = (
    ("other", r"(?:번호|순번|연번|no)|.*(?:성별|담임|교사|선생님|주소|관계|출석|결석|이메일).*|(?:학생|본인|아동|어린이|자녀|집).*(?:" + _PHONE + ")"),
    ("signed", r".*동의.*|서명(?:일|날짜|일자)"),
    ("birthday", r".*(?:생일|생년월일|출생).*|birth(?:day|date)?"),
    ("emergency_contacts", r"(?:비상|긴급).*"),
    ("phone", rf"(?:{_FAMILY}|가족)?(?:{_PHONE})(?:{_FAMILY}|{_PHONE})?"),
    ("guardian", rf"(?:{_FAMILY})(?:이름|성명|성함|명)?"),
    ("grade_class", r"학년[/및,·-]?반"),
    ("grade", r"(?:현재)?학년|grade"),
    ("class", r"반(?:이름|명)?|분반|소속반?|class"),
    ("name", r"(?:학생|어린이|아동|아이|자녀|원아)?(?:이름|성명|성함)(?:한글)?|(?:학생|아동|어린이)명?|name"),
    ("siblings", r".*(?:형제|자매|남매).*"),
    ("allergies", r".*(?:알레르기|알러지|알레르지).*"),
    ("health_note", r".*(?:건강|질병|질환|복용|지병).*"),
    ("going_home", r".*(?:귀가|하원).*"),
    ("pickup_people", r".*(?:데려|픽업|인계).*"),
    ("first_visit", r"첫방문일?|처음온날|최초방문일?|등록(?:일|일자|날짜)"),
    ("baptism", r".*세례.*|신급"),
    ("likes", r"좋아하는것"),
    ("memorized", r"암송.*"),
    ("favorite_song", r"좋아하는찬양"),
)


def means_of(title: str) -> str | None:
    """칸 제목의 뜻. 모르는 제목이면 None."""
    plain = re.sub(r"[\s*:()\[\]]", "", clean(title)).casefold()
    return next((means for means, pattern in _TITLES if re.fullmatch(pattern, plain)), None) if plain else None


_NAMELIKE = re.compile(r"[가-힣]{2,6}|[가-힣]{1,4} [가-힣]{1,5}|[가-힣](?: [가-힣]){1,4}|[A-Za-z][A-Za-z .'-]{1,38}")
_TOTALS = re.compile(r"합\s*계|총\s*계|소\s*계|총\s*인원|인원|총|계|평균|재적|이하\s*여백")
_FITS: dict[str, Callable[[Any], bool]] = {
    "name": lambda value: bool(_NAMELIKE.fullmatch(text_of(value))),
    "grade": lambda value: grade_of(value) is not None,
    "grade_class": lambda value: grade_of(value) is not None,
    "class": lambda value: len(text_of(value)) <= 15 and not phones_of(value),
    "signed": lambda value: day_of(value) is not None,
    "birthday": lambda value: day_of(value) is not None,
    "first_visit": lambda value: day_of(value) is not None,
    "phone": lambda value: bool(phones_of(value)),
}


def fits(page: Page, table: Table, column: Column) -> bool:
    """칸의 값이 정한 뜻과 맞는지. 셋 중 둘이 맞아야 한다."""
    check = _FITS.get(column.means)
    values = [value for line in _lines(table) if (value := page.cell(line, column.at)) is not None and (line, column.at) not in page.copies]
    return check is None or not values or sum(map(check, values)) * 3 >= len(values) * 2


def _lines(table: Table) -> range:
    return range(table.first, table.last + 1)


def title_of(page: Page, table: Table, at: int) -> str:
    """두 줄로 나뉜 칸 제목은 이어 붙인다. '보호자' 아래의 '연락처'는 '보호자 연락처'."""
    lines = []
    line = table.header
    while line > 0 and (line == table.header or (is_heading(page, line) and len(_distinct(page, line)) > 1)):
        lines.append(text_of(page.cell(line, at)))
        line -= 1
    return " ".join(dict.fromkeys(each for each in reversed(lines) if each))


def _distinct(page: Page, line: int) -> set[str]:
    return {text_of(value) for _, value in page.own(line)}


# 규칙으로 표 찾기


def is_form(pages: list[Page]) -> bool:
    return {*COLUMNS} <= {text_of(value) for value in pages[0].lines[0]}


def of_form(pages: list[Page]) -> list[Table]:
    """앱에서 내려받은 양식. 첫 시트의 첫 줄이 칸 제목이다."""
    page = pages[0]
    exact = dict(zip(COLUMNS, ("name", "grade", "class", "signed"), strict=True))
    titles = [text_of(value) for value in page.lines[0]]
    columns = [Column(at=at, means=exact.get(title) or _spare(title)) for at, title in enumerate(titles, start=1) if title]
    return [Table(sheet=1, header=1, first=2, last=max(2, len(page.lines)), class_from="column", grade_from="column", columns=columns)]


def _spare(title: str) -> str:
    means = means_of(title)
    return means if means in DETAILS else "other"


def guess(pages: list[Page], rooms: list[str]) -> list[Table]:
    """AI 없이 칸 제목과 값의 모양으로 표를 찾는다."""
    return [
        table
        for number, page in enumerate(pages, start=1)
        if not re.search(r"교사|선생님|봉사자|스태프|임원", page.title)
        for table in _with_titles(page, number, rooms) or _without_titles(page, number, rooms)
    ]


def _with_titles(page: Page, sheet: int, rooms: list[str]) -> list[Table]:
    headers = []
    line = 1
    while line <= len(page.lines):
        end = line
        while end <= len(page.lines) and _titles(page, end):
            end += 1
        if end > line:
            headers.append((line, end - 1))
        line = max(end, line + 1)
    tables = []
    for number, (top, header) in enumerate(headers):
        until = headers[number + 1][0] - 1 if number + 1 < len(headers) else len(page.lines)
        if until <= header:
            continue
        whole = Table(sheet=sheet, header=header, first=header + 1, last=until, columns=[])
        titles = {at: title_of(page, whole, at) for at in range(1, page.width + 1)}
        for part in _side_by_side(titles):
            columns = [Column(at=at, means=means_of(titles[at]) or "other") for at in part if titles[at] or _filled(page, whole, at)]
            table = _settled(page, whole.model_copy(update={"columns": columns}))
            if len(table.at("name")) == 1:
                tables += [_placed(page, each, top, rooms) for each in _sections(page, table)]
    return tables


def _titles(page: Page, line: int) -> bool:
    """칸 제목이 있는 줄. 제목이 하나뿐인 줄은 표의 이름일 수 있어 뺀다."""
    known = {text for text in _distinct(page, line) if means_of(text)}
    return is_heading(page, line) and (len(known) > 1 or (len(known) == 1 and "name" in map(means_of, known) and len(page.own(line)) == 1))


def _filled(page: Page, table: Table, at: int) -> bool:
    return any(page.cell(line, at) is not None for line in _lines(table))


def _side_by_side(titles: dict[int, str]) -> list[list[int]]:
    """'이름, 연락처, 이름, 연락처'처럼 옆으로 나란한 표를 나눈다."""
    named = [at for at, title in titles.items() if means_of(title) == "name"]
    if len(named) < 2:
        return [list(titles)]
    first = next(at for at, title in titles.items() if title)
    starts = [at for at, title in titles.items() if title and title == titles[first]]
    if len(starts) != len(named):
        starts = [first, *named[1:]]
    return [[at for at in titles if start <= at < end] for start, end in zip(starts, [*starts[1:], len(titles) + 1], strict=True)]


def _settled(page: Page, table: Table) -> Table:
    """제목의 뜻과 값이 다른 칸은 확신이 낮은 것으로 표시한다. O, X만 적은 '동의서' 칸은 날짜가 아니므로 읽지 않는다."""
    columns = []
    for column in table.columns:
        ok = fits(page, table, column)
        means = "other" if column.means == "signed" and not ok else column.means
        unsure = means != "other" and (column.unsure or not ok or (means == "first_visit" and "등록" in title_of(page, table, column.at)))
        columns.append(column.model_copy(update={"means": means, "unsure": unsure}))
    for only in CORE:  # 같은 뜻의 칸이 둘이면 앞의 것을 쓴다.
        for column in [column for column in columns if column.means == only][1:]:
            column.means, column.unsure = "other", False
    return table.model_copy(update={"columns": columns})


def _sections(page: Page, table: Table) -> list[Table]:
    """중간에 '사랑반'만 적은 줄이 있으면 그 줄마다 나눈다."""
    marks = [line for line in _lines(table) if is_label(page, line)]
    if not marks:
        return [table]
    starts = [(table.first, 0), *((line + 1, line) for line in marks)]
    ends = [*(line - 1 for line in marks), table.last]
    return [table.model_copy(update={"first": first, "last": last, "label": label}) for (first, label), last in zip(starts, ends, strict=True) if any(page.own(line) for line in range(first, last + 1))]


def is_label(page: Page, line: int) -> bool:
    """반이나 학년만 적은 줄."""
    said = _distinct(page, line)
    if len(said) != 1:
        return False
    [text] = said
    found = room_in(text, []) or re.search(r"\d\s*학년(?!도)", text)
    return bool(found) and not text.startswith(("*", "※")) and len(text) <= 40


def _placed(page: Page, table: Table, top: int, rooms: list[str]) -> Table:
    """반과 학년을 칸, 줄, 시트 이름 중 어디에서 읽을지 정한다."""
    label = table.label or next((line for line in range(top - 1, max(0, top - 5), -1) if len(_distinct(page, line)) == 1 and _says(text_of(page.own(line)[0][1]), rooms)), 0)
    text = text_of(page.own(label)[0][1]) if label else ""

    def place(means: str, said: Callable[[str], Any]) -> From:
        if table.at(means) or table.at("grade_class"):
            return "column"
        return "label" if said(text) else "sheet" if said(page.title) else "none"

    table = table.model_copy(update={"label": label})
    return table.model_copy(update={"class_from": place("class", lambda each: room_in(each, rooms)), "grade_from": place("grade", _grade_in)})


def _says(text: str, rooms: list[str]) -> bool:
    return bool(room_in(text, rooms) or _grade_in(text))


def _grade_in(text: str) -> int | None:
    found = re.search(r"(?<!\d)(\d)\s*학년(?!도)|초\s*(\d)(?!\d)", clean(text))
    return int(found[1] or found[2]) if found else None


def _without_titles(page: Page, sheet: int, rooms: list[str]) -> list[Table]:
    """칸 제목이 없는 명단. 값의 모양만 보므로 모두 확신이 낮다."""
    lines = [line for line in range(1, len(page.lines) + 1) if len(page.own(line)) > 1 or page.width == 1]
    if len(lines) < 2:
        return []
    whole = Table(sheet=sheet, first=lines[0], last=lines[-1], columns=[])

    def share(at: int, check: Callable[[Any], bool]) -> float:
        values = [value for line in lines if (value := page.cell(line, at)) is not None]
        return sum(map(check, values)) / len(values) if len(values) * 2 >= len(lines) else 0

    checks: list[tuple[str, Callable[[Any], bool]]] = [
        ("birthday", lambda value: day_of(value) is not None),
        ("phone", _FITS["phone"]),
        ("grade", lambda value: isinstance(value, str) and grade_of(value) is not None and not re.fullmatch(r"\d+", value)),
        ("class", lambda value: bool(_ROOM.fullmatch(text_of(value)))),
        ("name", _FITS["name"]),
    ]
    columns: list[Column] = []
    for at in range(1, page.width + 1):
        means = next((means for means, check in checks if means not in [each.means for each in columns] and share(at, check) >= 0.7), "other")
        columns.append(Column(at=at, means=means, unsure=means != "other"))
    table = whole.model_copy(update={"columns": columns})
    return [_placed(page, table, lines[0], rooms)] if table.at("name") else []


def blank(pages: list[Page]) -> list[Table]:
    """아무 방법으로도 찾지 못했을 때, 사람이 칸을 고를 표."""
    return [
        Table(sheet=number, first=1, last=len(page.lines), columns=[Column(at=at) for at in range(1, page.width + 1) if any(page.cell(line, at) is not None for line in range(1, len(page.lines) + 1))])
        for number, page in enumerate(pages, start=1)
    ]


# 확인


def sound(pages: list[Page], tables: list[Table]) -> list[Table]:
    """표가 파일 안에 있고 이름 칸이 하나인지 확인한다. 아니면 BadValue."""
    taken: Counter[tuple[int, int, int]] = Counter()
    good = []
    for table in tables:
        page = pages[table.sheet - 1] if table.sheet <= len(pages) else None
        places = [column.at for column in table.columns]
        if page is None or not (table.header < table.first <= table.last and table.first <= len(page.lines)) or table.label > len(page.lines):
            raise BadValue("표의 자리가 파일과 다릅니다. 파일을 다시 선택해 주세요.")
        if len(set(places)) != len(places) or any(at > max(page.width, 1) for at in places) or any(len(table.at(means)) > 1 for means in CORE):
            raise BadValue("이름, 학년, 반, 동의서 날짜는 한 칸씩만 선택할 수 있습니다.")
        table = table.model_copy(update={"last": min(table.last, len(page.lines))})
        if table.at("name"):
            taken.update((table.sheet, line, table.at("name")[0]) for line in _lines(table))
        good.append(table)
    if max(taken.values(), default=0) > 1:
        raise BadValue("같은 줄을 두 번 읽는 표가 있습니다. 파일을 다시 선택해 주세요.")
    return good


# 학생 읽기


def students(pages: list[Page], tables: list[Table], rooms: list[str], year: int, blanks: bool = False) -> tuple[list[Student], list[tuple[str, str]]]:
    """(학생, 읽지 않은 줄의 (자리, 글)). blanks면 이름이 없어도 다른 칸이 있는 줄을 모두 남긴다."""
    found: list[Student] = []
    read: set[tuple[int, int]] = set()
    for table in tables:
        page = pages[table.sheet - 1]
        read |= {(table.sheet, line) for line in (table.label, *_header_lines(page, table)) if line}
        if table.at("name"):
            for student in _Reader(page, table, rooms, year, len(pages) > 1).students(blanks):
                read.add((table.sheet, student.line))
                found.append(student)
    if len(found) > MAX_STUDENTS:
        raise BadValue(f"한 번에 {MAX_STUDENTS}명까지 등록할 수 있습니다.")
    return _united(pages, found), _left_out(pages, tables, read)


def _header_lines(page: Page, table: Table) -> list[int]:
    lines = [table.header]
    while lines[-1] > 1 and is_heading(page, lines[-1] - 1) and len(_distinct(page, lines[-1] - 1)) > 1:
        lines.append(lines[-1] - 1)
    return lines if table.header else []


class _Reader:
    def __init__(self, page: Page, table: Table, rooms: list[str], year: int, many: bool) -> None:
        self._page, self._table, self._rooms, self._year = page, table, rooms, year
        self._sheet = f"'{page.title}' 시트 " if many else ""
        label = text_of(page.cell(table.label, page.own(table.label)[0][0])) if table.label and page.own(table.label) else ""
        said = {"label": label, "sheet": page.title, "column": "", "none": ""}
        place = said[table.class_from]
        self._room = room_in(place, rooms) or (room_of(place, rooms) if table.class_from == "sheet" and not re.search(r"sheet|시트", place, re.I) else "")
        self._grade = _grade_in(said[table.grade_from])
        self._titles = {column.at: title_of(page, table, column.at) for column in table.columns}
        self._carry = {means for means in ("grade", "class", "grade_class") if self._first_only(means)}
        self._last: dict[str, Any] = {}

    def _first_only(self, means: str) -> bool:
        """합치지 않고 묶음의 첫 줄에만 적은 칸. 아래의 빈칸도 같은 값으로 본다."""
        [at] = self._table.at(means) or [0]
        rows = [line for line in _lines(self._table) if self._page.cell(line, self._table.at("name")[0]) is not None]
        filled = [line for line in rows if at and self._page.cell(line, at) is not None]
        return len(rows) > 2 and filled[:1] == rows[:1] and len(filled) * 2 <= len(rows)

    def students(self, blanks: bool) -> list[Student]:
        return [student for line in _lines(self._table) if (student := self._row(line, blanks))]

    def _row(self, line: int, blanks: bool) -> Student | None:
        page, table = self._page, self._table
        [name_at] = table.at("name")
        own = {at for at, _ in page.own(line)}
        others = [column for column in table.columns if column.means not in ("name", "other") and column.at in own]
        name = text_of(page.cell(line, name_at))
        if re.fullmatch(r"[가-힣](?: +[가-힣])+", name):
            name = name.replace(" ", "")  # 칸의 폭에 맞추려고 '홍 길 동'처럼 띄어 쓴 이름
        if self._repeats_titles(line):
            return None
        if any(_TOTALS.fullmatch(text_of(value)) for _, value in page.own(line)) or (not name and len(others) < (1 if blanks else 2)):
            return None
        if is_label(page, line) or name and not others and (len(name) > 20 or name.startswith(("*", "※", "-")) or line == table.label):
            return None
        student = Student(line, f"{self._sheet}{line}번째 줄", name, sheet=table.sheet)
        if name and not _NAMELIKE.fullmatch(name):
            student.unsure.append("name")
            student.hints.append("이름에 다른 글자가 함께 있습니다.")
        self._place(student)
        for column in table.columns:
            value = page.cell(line, column.at)
            if column.unsure and value is not None:
                student.unsure.append(column.means)
            if column.means in DETAILS or column.means.startswith("custom:") or column.means == "new":
                self._detail(student, column, value)
            elif column.means == "signed":
                student.consent_signed_on = day_of(value)
                if value is not None and student.consent_signed_on is None:
                    student.hints.append(f"동의서 날짜 '{text_of(value)}'를 읽지 못했습니다.")
        if student.grade is None and "birthday" in student.details and not table.at("grade") and (born := day_of(student.details["birthday"])):
            student.grade = self._year - born.year - 6
            student.unsure.append("grade")
            student.hints.append("생일로 계산한 학년입니다.")
        student.unsure = list(dict.fromkeys(student.unsure))
        return student

    def _repeats_titles(self, line: int) -> bool:
        """쪽마다 되풀이되는 칸 제목."""
        header = self._table.header
        return header > 0 and self._page.own(line) == self._page.own(header)

    def _value(self, line: int, means: str, student: Student) -> Any:
        [at] = self._table.at(means) or [0]
        value = self._page.cell(line, at)
        if value is None and means in self._carry:
            student.unsure.append("class" if means == "grade_class" else means)
            return self._last.get(means)
        self._last[means] = value
        return value

    def _place(self, student: Student) -> None:
        both = self._value(student.line, "grade_class", student)
        grade = self._value(student.line, "grade", student)
        room = self._value(student.line, "class", student)
        if isinstance(both if both is not None else grade, datetime | date):
            student.unsure.append("grade")
            student.hints.append("엑셀이 날짜로 바꾼 칸에서 읽은 학년입니다.")
        found = [grade_of(value) for value in (grade, both, room if not isinstance(room, int | float) and "학년" in text_of(room) else None)]
        student.grade = next((each for each in found if each is not None), self._grade if grade is None and both is None else None)
        text = f"{both.month}-{both.day}" if isinstance(both, datetime | date) else text_of(both if room is None else room)
        if both is not None and room is None and re.fullmatch(r"\D{0,5}\d{1,2}(?:\s*학년)?", text):
            text = ""  # 학년만 적은 칸
        student.class_name = room_of(text, self._rooms, student.grade) or (self._room if not text else "")

    def _detail(self, student: Student, column: Column, value: Any) -> None:
        text = text_of(value)
        if not text:
            return
        key, title, phones = column.means, self._titles[column.at], phones_of(value)
        if key == "new":
            key = f"new:{(title or f'{column.at}번째 칸')[:40]}"
        if key in ("birthday", "first_visit") and (day := day_of(value)):
            text = day.isoformat()
        if key == "guardian" and phones and not self._table.at("phone"):  # '보호자 (연락처)' 한 칸에 함께 적은 명단
            student.details.setdefault("phone", phones[0])
            text = re.sub(r"[\s,/()]+$|\(\s*\)", "", _MOBILE.sub("", text)).strip()
        elif key == "phone" and (phones or "phone" in student.details):
            named = re.sub(rf"{_PHONE}", "", title, flags=re.I).strip(" ()") or "보호자"
            called = [f"{caller or named} {phone}" for caller, phone in called_phones(value)] or [f"{named} {text}"]
            if "phone" not in student.details:
                student.details["phone"], called = phones[0], called[1:]
            key, text = "emergency_contacts", ", ".join(called)
        if text:
            student.details[key] = f"{student.details[key]}, {text}" if key in student.details else text


def _left_out(pages: list[Page], tables: list[Table], read: set[tuple[int, int]]) -> list[tuple[str, str]]:
    """학생으로 읽지 않은 줄. 빠진 학생이 없는지 사람이 확인한다."""
    used = {table.sheet for table in tables if table.at("name")}
    left = []
    for sheet, page in enumerate(pages, start=1):
        name = f"'{page.title}' 시트" if len(pages) > 1 else ""
        if sheet not in used:
            left.append((name or "이 파일", f"학생 명단으로 보이지 않아 읽지 않았습니다. 모두 {len(page.lines)}줄입니다."))
            continue
        titles = [page.own(table.header) for table in tables if table.sheet == sheet and table.header]
        top = min((table.header for table in tables if table.sheet == sheet and table.header), default=0)
        for line in range(1, len(page.lines) + 1):
            if (own := page.own(line)) and (sheet, line) not in read and own not in titles and (line > top or len(own) > 1):
                left.append((f"{name} {line}번째 줄".strip(), ", ".join(text_of(value) for _, value in own)[:80]))
    return left


def _united(pages: list[Page], found: list[Student]) -> list[Student]:
    """'전체' 시트와 반마다의 시트에 함께 있는 학생을 하나로 합친다. 서로 다른 내용이 하나라도 있으면 합치지 않는다."""
    kept: list[Student] = []
    by_name: dict[str, list[Student]] = {}
    for student in found:
        twin = next((each for each in by_name.get(_flat(student.name), []) if each.sheet != student.sheet and _agree(each, student)), None) if student.name else None
        if twin is None:
            kept.append(student)
            by_name.setdefault(_flat(student.name), []).append(student)
            continue
        both = replace(
            twin, grade=twin.grade if twin.grade is not None else student.grade, class_name=twin.class_name or student.class_name,
            consent_signed_on=twin.consent_signed_on or student.consent_signed_on, details={**student.details, **twin.details},
            unsure=[each for each in twin.unsure if each in student.unsure], hints=list(dict.fromkeys([*twin.hints, *student.hints, f"{student.where}의 같은 학생과 합쳤습니다."])),
        )
        kept[next(at for at, each in enumerate(kept) if each is twin)] = both
        by_name[_flat(student.name)] = [both if each is twin else each for each in by_name[_flat(student.name)]]
    return kept


def _agree(one: Student, other: Student) -> bool:
    pairs = [(one.grade, other.grade), (_flat(one.class_name), _flat(other.class_name)), (one.consent_signed_on, other.consent_signed_on)]
    pairs += [(one.details.get(key), other.details.get(key)) for key in {*one.details, *other.details}]
    return all(a in (None, "") or b in (None, "") or a == b for a, b in pairs)
