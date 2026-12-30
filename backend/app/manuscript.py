"""카톡으로 받는 송리스트와 설교 자료를 읽는다. 규칙만 쓰고, 확실하지 않은 줄은 버리지 않고 이유와 함께 돌려준다.

형식은 docs/plan/예배_자막_입력_형식.md를 따른다.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

Kind = Literal["songs", "sermon"]

_SONG = re.compile(r"\s*(\d{1,2})\s*[.)]\s*(?!\d{1,2}\s*[.(])(\S.*)")
_MARK = re.compile(r"AR|MR|[A-G][#b♯♭]?m?\s*key|[A-G][#b♯♭]?m?\s*키", re.IGNORECASE)
_BULLET = re.compile(r"\s*[-•*]\s*\S.*|.*(?<!\d)\d{1,2}\s*[.)]\s*\S.*")
_BLOCK = re.compile(r"\s*자료\s*(\d+)\s*[.:)]?(?:\s+(.*))?\s*")
_HEADER = re.compile(r"\s*(본문|제목)\s*[:：]\s*(.*?)\s*")
_DATE = re.compile(r"(?<!\d)(\d{4}|\d{2})\s*[.년/-]\s*(\d{1,2})\s*[.월/-]\s*(\d{1,2})(?!\d)")
_SHORT_DATE = re.compile(
    r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일"
    r"|(?:^[^\w/]*|[(\[]\s*|\s(?=[\d/]+\s*(?:$|[(]|주일|예배)))(\d{1,2})/(\d{1,2})(?![\d/])(?!\s*(?:박|절|장|번|곡|템포|부))"
)
"""연도 없는 날짜. '6/8박자'처럼 날짜가 아닌 것은 뺀다."""
_KEY_NOTE = re.compile(r"\s*[(（]([^()（）]*)[)）]\s*$")
"""제목 끝의 괄호. 안이 모두 음이나 AR, MR일 때만 표기로 본다."""
_BARE_KEY = re.compile(r"[A-G][#b♯♭]?m?")
_VIDEO = re.compile(r"\(?\s*영상\s*\d*\s*\)?")
_RED = re.compile(r"<([^<>]*)>")
_REFERENCE = re.compile(
    r"\(\s*([가-힣]+(?:\s?[123])?[가-힣]*)\s*(\d{1,3})\s*(?::|장)\s*(\d{1,3}[\d\s,~-]*)절?\s*(?:[_,]?\s*([^()\d][^()]*?))?\s*\)?\s*$"
)
_LABEL = re.compile(r"(verse|chorus|bridge|pre-?chorus|intro|outro|ending|tag|interlude|refrain|vamp|blank)\s*\d*", re.IGNORECASE)

BOOKS = frozenset(
    """창 출 레 민 신 수 삿 룻 삼상 삼하 왕상 왕하 대상 대하 스 느 에 욥 시 잠 전 아 사 렘 애 겔 단 호 욜 암 옵 욘 미 나 합 습 학 슥 말
    마 막 눅 요 행 롬 고전 고후 갈 엡 빌 골 살전 살후 딤전 딤후 딛 몬 히 약 벧전 벧후 요일 요이 요삼 유 계
    창세기 출애굽기 레위기 민수기 신명기 여호수아 사사기 룻기 사무엘상 사무엘하 열왕기상 열왕기하 역대상 역대하 에스라 느헤미야 에스더
    욥기 시편 잠언 전도서 아가 이사야 예레미야 예레미야애가 에스겔 다니엘 호세아 요엘 아모스 오바댜 요나 미가 나훔 하박국 스바냐 학개
    스가랴 말라기 마태복음 마가복음 누가복음 요한복음 사도행전 로마서 고린도전서 고린도후서 갈라디아서 에베소서 빌립보서 골로새서
    데살로니가전서 데살로니가후서 디모데전서 디모데후서 디도서 빌레몬서 히브리서 야고보서 베드로전서 베드로후서 요한일서 요한이서
    요한삼서 유다서 요한계시록""".split()
)
"""성경 책 이름. 본문은 앱에 넣지 않는다."""


@dataclass(frozen=True)
class Song:
    title: str
    marks: list[str]
    note: str
    unsure: list[str]


@dataclass(frozen=True)
class Block:
    """'자료 N' 하나."""

    name: str
    source: str
    body: str
    note: str
    video: bool
    unsure: list[str]


@dataclass(frozen=True)
class Reference:
    passage: str
    version: str | None
    known: bool
    """책 이름이 성경에 있는지."""


@dataclass
class Reading:
    held_on: date | None = None
    short_date: tuple[int, int] | None = None
    """연도 없이 적힌 (월, 일)."""
    title: str | None = None
    passage: str | None = None
    songs: list[Song] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    """인사와 전달 사항. 자막에 넣지 않고 담당자에게만 보여 준다."""
    unsure: list[tuple[str, str]] = field(default_factory=list)
    """(줄, 확인할 이유)."""


def tidy(text: str) -> str:
    """맥에서 온 한글 자모 분리와 줄바꿈 차이를 없앤다. 글자는 그대로 둔다."""
    text = unicodedata.normalize("NFC", text).replace("\ufeff", "").replace("\0", "")
    return re.sub(r"\r\n|[\r\u2028\u2029\v]", "\n", text).replace("\u00a0", " ").strip()


def decode(data: bytes) -> str:
    """txt 파일의 글자. 윈도우 메모장의 옛 한글 형식도 읽는다."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp949")


def kind_of(text: str) -> Kind | None:
    lines = text.splitlines()
    if any(_BLOCK.fullmatch(line) for line in lines) or any(_HEADER.fullmatch(line) for line in lines):
        return "sermon"
    return "songs" if any(_SONG.fullmatch(line) for line in lines) else None


def read(kind: Kind, text: str, received_on: date | None = None) -> Reading:
    """received_on은 원고를 받은 날. 연도 없는 날짜를 가장 가까운 앞뒤 날로 읽을 때 쓴다."""
    found = _read_songs(text) if kind == "songs" else _read_sermon(text)
    if found.held_on is None and found.short_date and received_on:
        found.held_on = _nearest(*found.short_date, received_on)
    return found


def _read_songs(text: str) -> Reading:
    found = Reading()
    for line in text.splitlines():
        if match := _SONG.fullmatch(line):
            number, song = int(match[1]), _song(match[2])
            if number != len(found.songs) + 1:
                song.unsure.append(f"번호가 순서와 다릅니다({number}번)")
            found.songs.append(song)
        elif found.held_on is None and (day := _date(line)):
            found.held_on = day
            found.notes.append(line.strip())
        elif line.strip():
            found.short_date = found.short_date or _short_date(line)
            if _BULLET.fullmatch(line):
                found.unsure.append((line.strip(), "곡인지 전달 사항인지 확실하지 않습니다"))
            else:
                found.notes.append(line.strip())
    return found


def _song(text: str) -> Song:
    text, note, unsure = _split_note(text)
    title, *rest = re.split(r"\s+[-–—]\s*|\s*[-–—]\s+", text)
    marks = []
    for part in rest:
        pieces = [piece.strip() for piece in re.split(r"[,/]", part) if piece.strip()]
        if pieces and all(_MARK.fullmatch(piece) for piece in pieces):
            marks += pieces
        else:
            title = f"{title} - {part}"
            unsure.append(f"'{part}'이(가) 제목인지 표기인지 확실하지 않습니다")
    while (match := _KEY_NOTE.search(title)) and match.start():
        pieces = [piece.strip() for piece in re.split(r"[,/]", match[1])]
        if not all(_MARK.fullmatch(piece) or _BARE_KEY.fullmatch(piece) for piece in pieces):
            break
        title, marks = title[: match.start()], pieces + marks
    return Song(title.strip(), marks, note, unsure)


def _read_sermon(text: str) -> Reading:
    found = Reading()
    blocks: list[tuple[int, list[str]]] = []
    for line in text.splitlines():
        if match := _BLOCK.fullmatch(line):
            blocks.append((int(match[1]), [match[2] or ""]))
        elif blocks:
            blocks[-1][1].append(line)
        elif header := _HEADER.fullmatch(line):
            if header[1] == "본문":
                found.passage = header[2] or None
            else:
                found.title = header[2] or None
        elif found.held_on is None and (day := _date(line)):
            found.held_on = day
        elif line.strip():
            found.short_date = found.short_date or _short_date(line)
            found.notes.append(line.strip())
    for place, (number, lines) in enumerate(blocks, start=1):
        made = block(f"자료 {number}", "\n".join(lines).strip())
        if number != place:
            made.unsure.append(f"자료 번호가 순서와 다릅니다({place}번째 자리)")
        found.blocks.append(made)
    if not blocks:
        found.unsure = [(line, "'자료 1.' 형식을 찾지 못했습니다") for line in found.notes]
        found.notes = []
    return found


def block(name: str, source: str) -> Block:
    lines: list[str] = []
    notes: list[str] = []
    unsure: list[str] = []
    for line in source.splitlines():
        if notes and line.strip():
            unsure.append("화면 지시 뒤에 글이 더 있습니다. 자막에 넣을 글인지 확인해 주세요")
        body, note, doubts = _split_note(line)
        lines.append(body.rstrip())
        unsure += doubts
        if note:
            notes.append(note)
    body = "\n".join(lines).strip()
    if "\n\n" in re.sub(r"\n[ \t]+\n", "\n\n", body):
        unsure.append("중간에 빈 줄이 있습니다. 한 장에 들어갈 글인지 확인해 주세요")
        body = re.sub(r"\n\s*\n", "\n", body)
    if (match := _REFERENCE.search(body)) and not body.endswith(")"):
        body += ")"
    video = _VIDEO.fullmatch(body) is not None
    return Block(name, source, "" if video else body, " / ".join(notes), video, list(dict.fromkeys(unsure)))


def _split_note(line: str) -> tuple[str, str, list[str]]:
    """'/' 뒤의 화면 지시를 나눈다. '그리고/또는'처럼 붙여 쓴 '/'는 글로 두고 확인을 요청한다."""
    pieces = re.split(r"(?:^|\s+)/\s*|/(?:\s+|$)", line)
    body, notes = pieces[0], [piece.strip() for piece in pieces[1:] if piece.strip()]
    unsure = []
    if len(notes) > 1:
        unsure.append("'/'가 여러 번 있습니다. 첫 '/' 앞까지만 자막에 넣었습니다")
    if "/" in body:
        unsure.append("'/'가 글인지 화면 지시인지 확실하지 않습니다")
    return body, " / ".join(notes), unsure


def _date(line: str) -> date | None:
    if match := _DATE.search(line):
        year, month, day = (int(part) for part in match.groups())
        try:
            return date(year if year > 99 else 2000 + year, month, day)
        except ValueError:
            return None
    return None


def _short_date(line: str) -> tuple[int, int] | None:
    match = _SHORT_DATE.search(line)
    if match is None:
        return None
    month, day = (int(part) for part in match.groups() if part)
    try:
        date(2000, month, day)
    except ValueError:
        return None
    return month, day


def _nearest(month: int, day: int, base: date) -> date | None:
    """base의 앞뒤에서 가장 가까운 날. 12월에 받은 '1월 3일'은 다음 해이고, 1월에 받은 '12월 27일'은 지난해이다."""
    found = []
    for year in (base.year - 1, base.year, base.year + 1):
        try:
            found.append(date(year, month, day))
        except ValueError:
            continue  # 2월 29일이 없는 해
    return min(found, key=lambda each: abs(each - base), default=None)


def reference(body: str) -> Reference | None:
    """끝에 적힌 성경 출처. 닫는 괄호가 없어도 읽는다."""
    match = _REFERENCE.search(plain(body))
    if match is None:
        return None
    book = match[1].replace(" ", "")
    return Reference(f"{match[1]} {match[2]}:{match[3].strip()}", (match[4] or "").strip() or None, book in BOOKS)


def parts(body: str) -> list[dict[str, str | bool]]:
    """화면에 그릴 조각. < > 구절은 빨간 글씨이고 기호는 빠진다."""
    found: list[dict[str, str | bool]] = []
    for place, piece in enumerate(_RED.split(body)):
        if piece:
            found.append({"text": piece, "red": place % 2 == 1})
    return found


def plain(body: str) -> str:
    return _RED.sub(r"\1", body)


def red(body: str) -> list[str]:
    return [piece for piece in _RED.findall(body) if piece.strip()]


def split(text: str, lines: int | None = None) -> list[str]:
    """빈 줄마다 한 장. lines를 주면 한 장을 그 줄 수 이하로 더 나눈다."""
    found = []
    for paragraph in re.split(r"\n\s*\n", tidy(text)):
        kept = [line.strip() for line in paragraph.splitlines() if line.strip()]
        size = lines or len(kept) or 1
        found += ["\n".join(kept[start : start + size]) for start in range(0, len(kept), size)]
    return found


def looks_like_label(slide: str) -> bool:
    """ProPresenter는 'Chorus 1'처럼 묶음 이름만 있는 줄을 글이 아닌 묶음 이름으로 읽는다."""
    return any(_LABEL.fullmatch(line.strip()) for line in slide.splitlines())


def added_words(source: str, body: str) -> list[str]:
    """원고에 없는 말."""

    def letters(text: str) -> str:
        return "".join(letter for letter in text if letter.isalnum())

    known = letters(source)
    return list(dict.fromkeys(word for word in plain(body).split() if letters(word) and letters(word) not in known))
