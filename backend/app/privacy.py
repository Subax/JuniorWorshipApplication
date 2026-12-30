"""글에 학생 이름이나 전화번호가 있는지 확인한다. 업무 구역에 저장하거나 AI에 보내기 전에 쓴다."""

import re
import unicodedata
from dataclasses import dataclass

from app.db import Conn
from app.forms import BadValue

PHONE = re.compile(r"(?<!\d)(?:01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}|0\d{1,2}[-.\s)]\s?\d{3,4}[-.\s]\d{4})(?!\d)")
_AFTER = (
    r"(?:이)?(?:가|은|는|을|를|의|도|와|과|랑|야|아|에게|에게서|한테|한테서|께|께서|네|만|까지|부터|처럼|보다|하고|이나|나|씨|군|양"
    r"|라고|라는|라서|라며|입니다|였습니다|였고|였는데|여서|예요|이에요)?(?:도|는|만|의|은|가|를)?(?![가-힣])"
)
"""이름 뒤에 붙는 말. 여기서 낱말이 끝나야 이름으로 본다. '하나'라는 학생이 있어도 '하나님'은 이름이 아니다."""


@dataclass(frozen=True)
class Found:
    sure: list[str]
    """학생의 성과 이름, 전화번호."""
    maybe: list[str]
    """성을 뺀 이름과 같은 낱말. 이름이 아닌 보통 낱말일 수 있다."""


class NameCheck:
    def __init__(self, names: list[str]) -> None:
        full, given = [], []
        hidden: dict[str, int] = {}
        for name in names:
            letters = "".join(name.split())
            if len(letters) < 2:
                continue
            spaced = r"\s*".join(map(re.escape, letters))
            full.append(spaced if len(letters) > 2 else rf"(?<![가-힣]){spaced}{_AFTER}")
            hidden[spaced if len(letters) > 2 else rf"(?<![가-힣]){spaced}(?={_AFTER})"] = len(letters)
            if len(letters) in (3, 4) and letters == name:
                given.append(rf"(?<![가-힣])({re.escape(letters[-2:])}){_AFTER}")
                # '하나님'은 이름이 아니지만 '두리님'은 이름이다.
                honored = "" if letters[-2:] == "하나" else "|님"
                hidden[rf"(?<![가-힣]){re.escape(letters[-2:])}(?={_AFTER}{honored})"] = 0
        self._full = re.compile("|".join(full)) if full else None
        self._given = re.compile("|".join(given)) if given else None
        # 긴 이름부터 찾아야 이름의 일부만 가려지지 않는다.
        self._hidden = re.compile("|".join(sorted(hidden, key=lambda each: -hidden[each]))) if hidden else None

    def find(self, text: str) -> Found:
        sure = [match[0] for match in PHONE.finditer(text)]
        if self._full:
            sure += [match[0] for match in self._full.finditer(text)]
            text = self._full.sub(" ", text)
        maybe = [match[0] for match in self._given.finditer(text)] if self._given else []
        return Found(list(dict.fromkeys(sure)), list(dict.fromkeys(maybe)))


    def hide(self, text: str, labels: dict[str, str]) -> str:
        """이름은 [이름1]처럼 번호를 붙여, 이름일 수도 있는 낱말까지 가린다. labels를 함께 쓰면 같은 이름은 같은 번호가 된다."""

        def label(match: re.Match[str]) -> str:
            return labels.setdefault("".join(match[0].split()), f"[이름{len(labels) + 1}]")

        text = clean(text)
        for name, pattern in _PRIVATE:
            text = pattern.sub(name, text)
        return self._hidden.sub(label, text) if self._hidden else text

    def leaves(self, text: str) -> bool:
        """가린 뒤에도 이름이나 연락처가 남아 있는지."""
        found = self.find(clean(text))
        return bool(found.sure or found.maybe or any(pattern.search(text) for _, pattern in _PRIVATE))


def clean(text: str) -> str:
    """모양만 다른 글자(자모 분리, 전각 숫자)와 보이지 않는 글자로 검사를 피하지 못하게 한다."""
    return "".join(letter for letter in unicodedata.normalize("NFKC", text) if unicodedata.category(letter) != "Cf")


_NOT_ADDRESS = r"(?!\d|\s?(?:명|개|장|분|시|일|번(?!길|지)|원|차|조|팀|곳|주|월|년|학년|가지|회|끼|권|대|세|살|단계|%|,\d))"
_PRIVATE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("[이메일]", re.compile(r"[\w.+-]+\s?@\s?[\w-]+(?:\.[\w-]+)+")),
    # 휴대폰과 일반 전화. 나라 번호를 붙이거나 기호를 섞어 쓴 번호도 찾는다.
    ("[전화번호]", re.compile(r"(?<!\d)(?:\+?82[\s.\-)]{0,3}0?|0)1[016789](?:[\s.\-/·)]{0,3}\d){7,8}(?!\d)")),
    ("[전화번호]", PHONE),
    # 숫자가 열 자리 이상인 계좌번호와 주민등록번호.
    ("[계좌번호]", re.compile(r"(?<![\d-])(?=(?:-?\d){10,16}(?![\d-]))\d{2,8}(?:-\d{1,8}){1,4}(?![\d-])|(?<!\d)\d{10,16}(?!\d)")),
    ("[주소]", re.compile(
        rf"(?:[가-힣]+(?:특별시|광역시|시|도|군|구|읍|면)\s+)*[가-힣]+\d*(?:(?<![으따스])로|길)\s?\d+(?:번길\s?\d+)?(?:-\d+)?{_NOT_ADDRESS}"
        r"(?:\s?\d+동)?(?:\s?\d+호)?|[가-힣]+(?:동|리|읍|면)\s?\d+(?:-\d+)?\s?번지|\d+동\s?\d+호"
    )),
)


def everyone(conn: Conn) -> NameCheck:
    """AI에 보내기 전에 가릴 이름: 학생, 신청한 아이, 보호자, 선생님. 이름은 이 컴퓨터 안에서만 비교한다."""
    names = [
        row["name"]
        for row in conn.execute(
            """select name from students union select name from teachers where role <> 'tablet'
               union select child_name from personal.order_people"""
        )
    ]
    for row in conn.execute(
        """select distinct on (student_id) body #>> '{basic,guardian}' as guardian, body #>> '{basic,siblings}' as siblings
           from personal.child_revisions order by student_id, revision desc"""
    ):
        for word in re.findall(r"(?<![가-힣])[가-힣]{2,5}", f"{row['guardian'] or ''} {row['siblings'] or ''}"):
            if found := _NAME.fullmatch(word):
                names.append(found[1])
    return NameCheck(sorted(set(names)))


_NAME = re.compile(
    r"(?!(?:외|친|큰|작은)?(?:어머니|아버지|엄마|아빠|할머니|할아버지|이모|고모|삼촌|언니|누나|오빠|동생))"
    r"((?:남궁|황보|제갈|사공|선우|독고)[가-힣]{1,2}|"
    r"[김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노하곽성차주우구민진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용가][가-힣]{1,2}?)"
    r"(?:이|가|은|는|와|과|님|씨)?"
)
"""보호자와 형제자매 칸은 자유롭게 쓰므로, 성으로 시작하는 두세 글자의 낱말만 이름으로 본다."""


def name_check(conn: Conn) -> NameCheck:
    return NameCheck([row["name"] for row in conn.execute("select distinct name from students order by name")])


def refuse_names(conn: Conn, *texts: str) -> str | None:
    """학생 정보가 분명하면 BadValue. 이름일 수도 있는 낱말은 안내 문구로 돌려준다."""
    found = name_check(conn).find("\n".join(texts))
    if found.sure:
        raise BadValue(f"학생 이름이나 전화번호가 있어 저장하지 않았습니다. 지우고 다시 등록해 주세요: {', '.join(found.sure)}")
    if found.maybe:
        return f"학생 이름일 수 있는 낱말이 있습니다. 확인해 주세요: {', '.join(found.maybe)}"
    return None
