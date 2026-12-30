"""명단에서 AI에 보낼 '표의 모양'을 만든다. 칸에 적힌 이름, 연락처, 생일은 이 파일을 지나면 모두 [이름꼴], [전화꼴] 같은 모양이 된다.

지울 것을 찾는 대신 보내도 되는 것만 남긴다: KNOWN에 있는 칸 제목의 말, 모양의 이름, 몇 가지 기호, 줄과 칸의 번호.
모르는 글은 어디에 있든(시트 이름, 제목 줄, 합친 칸) 글자를 보내지 않는다.
"""

import re
import unicodedata
from collections import Counter
from datetime import date, datetime, time
from typing import Any

from app.forms import Refused
from app.privacy import PHONE, clean
from app.roster_book import Page

MAX_DESCRIBED = 150
"""시트마다 보내는 줄의 수. 모양이 같은 줄은 하나로 묶은 뒤에 센다."""

KNOWN = frozenset(
    """번호 순번 연번 이름 성명 성함 명단 명부 목록 학생 학생명 어린이 아동 아이 자녀 원아 학년 학년도 소속 부서 구분 분반 반이름 반명 학급 담임 교사 선생님
    초등부 유년부 유치부 유아부 영아부 초등학교 초등학생 학교 학교명 재학 성별 남녀 생일 생년월일 생년 출생 출생일 출생년도 나이 연령
    주소 거주지 집주소 연락처 연락 전화 전화번호 휴대폰 휴대폰번호 핸드폰 핸드폰번호 휴대전화 비상 비상연락처 긴급 긴급연락처 이메일
    보호자 보호자명 부모 부모님 학부모 아버지 어머니 아빠 엄마 할머니 할아버지 조부모 부모님성함 관계 가족 가족사항 형제 자매 형제자매 남매
    알레르기 알러지 음식 건강 건강상태 질병 질환 복용 주의사항 특이사항 참고사항 전달사항 기타사항 비고 메모 기타 참고 내용
    귀가 귀가방법 하원 방법 픽업 인계 데려갈 데려가는 있는 사람 세례 유아세례 세례일 입교 신급 첫방문 방문 방문일 최초 등록 등록일 등록일자
    동의 동의서 동의서명 동의일 개인정보 서명 서명날짜 제출 제출일 일자 날짜 출석 결석 출결 출석부 새친구 새신자 교회 주일학교 합계 총계 소계 인원 총인원 재적 현황
    좋아하는 찬양 암송 확인 여부 작성 작성일 기준 전체 년도 상반기 하반기 시트""".split()
)
"""칸 제목과 표 제목에 쓰는 말. 사람의 이름으로 쓰이는 말은 넣지 않는다(예: 사랑, 은혜, 하늘, 유아, 주일)."""
_ALONE = frozenset("반 부 모 명 년 월 일 생 총 계 및 수 것".split())
"""한 글자의 말. 그 자리에 한 글자만 따로 있을 때만 남긴다. 붙여 쓴 '모세'를 '모'와 '세'로 보고 보내면 안 된다."""
_LATIN = frozenset("no name grade class phone tel hp mobile email birthday birth date memo note sheet school parent".split())
SHAPES = {
    "이름꼴": "한글 두세 글자나 네 글자의 낱말", "글": "그 밖의 글", "영문": "영문 글", "수": "숫자", "한자리수": "1에서 9 사이의 숫자", "여섯자리수": "숫자 여섯 자리",
    "여덟자리수": "숫자 여덟 자리", "긴수": "더 긴 숫자", "수-수": "'3-2' 같은 숫자 두 개", "전화꼴": "전화번호", "날짜꼴": "연월일", "월일꼴": "월과 일", "학년꼴": "'3학년'이나 '초3'",
    "반꼴": "'사랑반'이나 '2반'", "학년반꼴": "'3학년 2반'", "학교꼴": "초등학교 이름", "표시": "O, X 같은 표시",
}
_LABEL = re.compile("|".join(rf"\[{re.escape(name)}\]" for name in SHAPES))
_FRAME = frozenset("시트 이름 줄 나머지 생략".split())
_MARKS = "()/·.,:-~&+*#'"
_CHECKS = frozenset("OXVoxv○◯●×✓✔√ㅇ0")
_NOT_ROOMS = frozenset("일반 전반 후반 초반 중반 기반 절반 동반 위반".split())
_TOKENS = re.compile(r"\d+\s*학년\s*\d+\s*반(?![가-힣])|(?:\d+\s*학년|초\s*\d)(?![가-힣\d])|\d+\s*반(?![가-힣])|[가-힣]+|[A-Za-z]+|\d+|\s+|.", re.S)
_DATE = re.compile(r"(?:19|20)?\d{2}\s*[-./년]\s*\d{1,2}\s*[-./월]\s*\d{1,2}\s*[.일]?(?:생|\s*\([월화수목금토일]\))?")
_GRADE = r"(?:초등학교|초등|초)?\s*\d{1,2}\s*학년|(?:초등|초)\s*\d"
_LONG_NAME = r"(?:남궁|황보|제갈|사공|선우|독고)[가-힣]{1,3}"


def describe(pages: list[Page]) -> list[str]:
    """시트마다 AI가 읽을 글."""
    return [_checked(_page(page)) for page in pages]


def _page(page: Page) -> str:
    out = [f"시트 이름: {words(page.title)}"] if page.title else []
    group: _Group | None = None
    shown = 0
    for line in range(1, len(page.lines) + 1):
        cells = page.own(line)
        heading = is_heading(page, line)
        shapes = {at: words(str(value)) if heading and isinstance(value, str) else cell(value) for at, value in cells}
        if group and not heading and group.takes(shapes):
            group.add(line, shapes)
            continue
        if group:
            out.append(group.text())
        group = None
        if not cells:
            continue
        if (shown := shown + 1) > MAX_DESCRIBED:
            return "\n".join([*out, "나머지 줄 생략"])
        group = _Group(heading, {at: _span(page, line, at) for at in shapes})
        group.add(line, shapes)
    return "\n".join([*out, *([group.text()] if group else [])])


_ALIKE = (frozenset(("[이름꼴]", "[글]", "[영문]", "[학교꼴]", "[표시]")), frozenset(("[수]", "[한자리수]", "[여섯자리수]", "[여덟자리수]", "[날짜꼴]", "[월일꼴]", "[수-수]")))
"""한 칸에 섞여 나와도 같은 표로 보는 모양."""


class _Group:
    """이어진 줄 중 모양이 비슷한 것의 묶음."""

    def __init__(self, heading: bool, spans: dict[int, int]) -> None:
        self._heading, self._spans = heading, spans
        self._lines: list[int] = []
        self._cells: dict[int, Counter[str]] = {}

    def takes(self, shapes: dict[int, str]) -> bool:
        shared = [at for at in shapes if at in self._cells]
        return not self._heading and len(shapes) > 1 and len(self._cells) > 1 and len(shared) * 2 >= len(shapes) and all(
            shapes[at] in self._cells[at] or any({shapes[at], *self._cells[at]} <= alike for alike in _ALIKE) for at in shared
        )

    def add(self, line: int, shapes: dict[int, str]) -> None:
        self._lines.append(line)
        for at, shape in shapes.items():
            self._cells.setdefault(at, Counter())[shape] += 1

    def text(self) -> str:
        first, last = self._lines[0], self._lines[-1]
        cells = []
        for at, shapes in sorted(self._cells.items()):
            place = f"{at}~{self._spans[at]}" if self._spans.get(at, at) > at else str(at)
            full = len(shapes) == 1 and shapes.total() == len(self._lines)
            cells.append(f"{place}=" + ",".join(shape if full else f"{shape}({count}줄)" for shape, count in shapes.most_common()))
        return f"{first}줄: " + " ".join(cells) if first == last else f"{first}~{last}줄: " + " ".join(cells)


def _span(page: Page, line: int, at: int) -> int:
    end = at
    while (line, end + 1) in page.copies and page.cell(line, end + 1) == page.cell(line, at):
        end += 1
    return end


def is_heading(page: Page, line: int) -> bool:
    """칸 제목이나 표 제목으로 보이는 줄. 여기에서도 모르는 말은 보내지 않으므로, 잘못 골라도 이름이 나가지는 않는다."""
    cells = [value for _, value in page.own(line)]
    texts = [value for value in cells if isinstance(value, str)]
    known = sum(map(_all_known, texts))
    filled = any(isinstance(value, date) or (isinstance(value, str) and PHONE.search(clean(value))) for value in cells)
    return known > 1 or (not filled and (known == 1 or (len(cells) == 1 and bool(texts))))


def words(text: str) -> str:
    """제목 줄의 글. 낱말마다 아는 말만 남긴다. 한 글자의 말과 영문은 글 전체가 아는 말일 때만 남긴다: '모 세라'의 '모'는 성이다."""
    if PHONE.search(clean(text)) or _DATE.search(clean(text)):
        return cell(text)
    out: list[str] = []
    whole = _all_known(text)
    for token in _TOKENS.findall(_joined(text)):
        plain = "".join(token.split())
        if not plain:
            out.append(" ")
        elif re.fullmatch(r"\d+학년\d+반", plain):
            out.append("[학년반꼴]")
        elif re.fullmatch(r"\d+학년|초\d", plain):
            out.append("[학년꼴]")
        elif re.fullmatch(r"\d+반", plain):
            out.append("[반꼴]")
        elif re.fullmatch(r"[가-힣]+", plain):
            counted = plain in "년월일명" and out[-1:] == ["[수]"]
            out.append(plain if whole or counted or (len(plain) > 1 and _known(plain)) else _hidden(plain))
        elif re.fullmatch(r"[A-Za-z]+", plain):
            out.append(plain if whole else "[영문]")
        elif plain.isdigit():
            out.append("[수]")
        elif plain in _MARKS:
            out.append(plain)
        elif plain.isalnum():
            out.append("[글]")
    return re.sub(r"\[영문\](?:\s*\[영문\])+", "[영문]", " ".join("".join(out).split())) or "[글]"


def cell(value: Any) -> str:
    """학생이 적힌 줄의 칸. 글자는 하나도 남기지 않는다."""
    if isinstance(value, bool):
        return "[표시]"
    if isinstance(value, datetime | date | time):
        return "[날짜꼴]"
    text = " ".join(clean(str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)).split())
    plain = text.replace(" ", "")
    if PHONE.search(text) or re.fullmatch(r"0?1[016789]\d{7,8}", plain):
        return "[전화꼴]"
    if plain in _CHECKS:
        return "[표시]"
    if re.fullmatch(r"\d+", plain):
        return "[한자리수]" if len(plain) == 1 else {6: "[여섯자리수]", 8: "[여덟자리수]"}.get(len(plain), "[수]" if len(plain) < 9 else "[긴수]")
    if re.fullmatch(r"-?[\d.,]+", plain):
        return "[날짜꼴]" if _DATE.fullmatch(text) else "[수]"
    for shape, pattern in (
        ("[날짜꼴]", _DATE.pattern), ("[월일꼴]", r"\d{1,2}\s*월\s*\d{1,2}\s*일?"), ("[수-수]", r"\d{1,2}\s*[-/]\s*\d{1,2}"), ("[학년반꼴]", rf"(?:{_GRADE})\s*[가-힣\d]{{1,6}}\s*반"),
        ("[학년꼴]", _GRADE), ("[학교꼴]", r"[가-힣]{1,8}(?:초|초등학교)"),
    ):
        if re.fullmatch(pattern, text):
            return shape
    if re.fullmatch(r"[가-힣\d]{1,7}반", plain) and plain not in _NOT_ROOMS:
        return "[반꼴]"
    if re.fullmatch(rf"[가-힣]{{2,4}}|{_LONG_NAME}", plain):
        return "[이름꼴]"
    return "[영문]" if re.fullmatch(r"[A-Za-z .,'-]+", text) else "[글]"


def _hidden(word: str) -> str:
    if re.fullmatch(r"[가-힣]{1,7}반", word) and word not in _NOT_ROOMS:
        return "[반꼴]"
    return "[이름꼴]" if re.fullmatch(rf"[가-힣]{{2,4}}|{_LONG_NAME}", word) else "[글]"


def _joined(text: str) -> str:
    """'이  름'처럼 한 글자씩 띄어 쓴 말을 붙인다."""
    return re.sub(r"(?<![가-힣])[가-힣](?:[ \u3000]+[가-힣])+(?![가-힣])", lambda found: "".join(found[0].split()), clean(text))


def _known(word: str) -> bool:
    """KNOWN의 말이거나, 두 글자 이상인 KNOWN의 말을 이어 붙인 것(보호자연락처)."""
    if word in KNOWN or word in _ALONE:
        return True
    return any(word[:cut] in KNOWN and _known(word[cut:]) and len(word) - cut > 1 for cut in range(2, len(word) - 1))


def _hangul(text: str) -> list[str]:
    return re.findall(r"[가-힣]+", _joined(text))


def _all_known(text: str) -> bool:
    """'보호자(연락처)'처럼 아는 말로만 된 글."""
    found = _hangul(text)
    return all(map(_known, found)) and all(each.lower() in _LATIN for each in re.findall(r"[^\W\d_가-힣]+", clean(text))) and (bool(found) or bool(re.search("[A-Za-z]", text)))


def _checked(text: str) -> str:
    """보내기 직전에 다시 확인한다. 아는 말이 아닌 글자나 줄과 칸의 번호가 아닌 숫자가 하나라도 있으면 보내지 않는다."""
    rest = re.sub(r"(?<!\d)\d{1,4}(?:~\d{1,4})?(?=줄|=)", " ", _LABEL.sub(" ", text))
    hangul = all(word in _FRAME or _known(word) for word in re.findall(r"[가-힣]+", rest))
    others = all(word.lower() in _LATIN for word in re.findall(r"[^\W\d_가-힣]+", rest))
    if not (hangul and others) or re.search(r"\d", rest) or unicodedata.normalize("NFKC", rest) != rest:
        raise Refused("표의 모양에 모르는 글이 남아 있어 AI에 보내지 않았습니다.")
    return text
