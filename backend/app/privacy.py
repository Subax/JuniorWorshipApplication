"""글에 학생 이름이나 전화번호가 있는지 확인한다. 업무 구역에 저장하거나 AI에 보내기 전에 쓴다."""

import re
from dataclasses import dataclass

from app.db import Conn
from app.forms import BadValue

PHONE = re.compile(r"(?<!\d)(?:01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}|0\d{1,2}[-.\s)]\s?\d{3,4}[-.\s]\d{4})(?!\d)")
_AFTER = r"(?:이|가|은|는|을|를|의|도|와|과|랑|야|아|에게|한테|이가|이는|이를|이의|이도|이와|이랑|이에게|이한테|네)?(?![가-힣])"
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
        for name in names:
            letters = "".join(name.split())
            if len(letters) < 2:
                continue
            spaced = r"\s*".join(map(re.escape, letters))
            full.append(spaced if len(letters) > 2 else rf"(?<![가-힣]){spaced}{_AFTER}")
            if len(letters) in (3, 4) and letters == name:
                given.append(rf"(?<![가-힣])({re.escape(letters[-2:])}){_AFTER}")
        self._full = re.compile("|".join(full)) if full else None
        self._given = re.compile("|".join(given)) if given else None

    def find(self, text: str) -> Found:
        sure = [match[0] for match in PHONE.finditer(text)]
        if self._full:
            sure += [match[0] for match in self._full.finditer(text)]
            text = self._full.sub(" ", text)
        maybe = [match[0] for match in self._given.finditer(text)] if self._given else []
        return Found(list(dict.fromkeys(sure)), list(dict.fromkeys(maybe)))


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
