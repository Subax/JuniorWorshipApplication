"""찬양 연결. ProPresenter 보관함의 제목과 비교한다. 없는 곡의 가사는 사용자가 보내며, 앱이 찾거나 수집하지 않는다."""

import re
import unicodedata
from collections.abc import Iterable
from datetime import date
from difflib import SequenceMatcher

from app.db import Conn, Row

ALIKE = 0.75
"""이보다 비슷한 제목만 후보로 보여 준다."""
MAX_CANDIDATES = 8
_OURS = re.compile(r"^\d{4}-\d\d-\d\d | \d+판$")
"""이 앱이 파일 이름에 붙인 날짜와 판."""


def key(title: str) -> str:
    """띄어쓰기, 문장 부호, 대소문자, 맥의 자모 분리를 무시한 제목."""
    title = _OURS.sub("", unicodedata.normalize("NFC", title).strip())
    return "".join(letter for letter in unicodedata.normalize("NFKC", title).casefold() if letter.isalnum())


def library(conn: Conn) -> list[Row]:
    return conn.execute("select uuid, title, library from studio_library order by title, uuid").fetchall()


def candidates(title: str, titles: Iterable[Row]) -> list[Row]:
    """비슷한 순서. exact는 표기만 다르고 같은 제목."""
    wanted = key(title)
    if not wanted:
        return []
    found = []
    for item in titles:
        other = key(item["title"])
        if other == wanted:
            score = 2.0
        elif min(len(other), len(wanted)) >= 2 and (wanted in other or other in wanted):
            score = 1.0
        else:
            score = SequenceMatcher(None, wanted, other).ratio()
        if score >= ALIKE:
            found.append((score, item))
    found.sort(key=lambda pair: (-pair[0], pair[1]["title"], pair[1]["uuid"]))
    return [{**item, "exact": score == 2.0} for score, item in found[:MAX_CANDIDATES]]


def link_sure_ones(conn: Conn, held_on: date) -> bool:
    """같은 제목이 하나뿐이고 비슷한 다른 곡도 없을 때만 자동으로 연결한다. 후보가 여럿이면 사람이 고른다."""
    titles, linked = library(conn), False
    for song in conn.execute(
        "select id, title from worship_songs where held_on = %s and library_uuid is null and not by_hand and lyrics is null", (held_on,)
    ).fetchall():
        found = candidates(song["title"], titles)
        if len(found) == 1 and found[0]["exact"]:
            conn.execute(
                "update worship_songs set library_uuid = %s, linked_title = %s where id = %s", (found[0]["uuid"], found[0]["title"], song["id"])
            )
            linked = True
    return linked


def follow_new_ids(conn: Conn, held_on: date) -> None:
    """보관함에서 고유번호만 바뀐 곡을 따라간다. 연결할 때의 제목과 똑같은 곡이 하나뿐일 때만이다."""
    conn.execute(
        """update worship_songs s set library_uuid = l.uuid
           from (select title, min(uuid) as uuid from studio_library group by title having count(*) = 1) l
           where s.held_on = %s and l.title = s.linked_title and s.library_uuid is not null
             and not exists (select from studio_library k where k.uuid = s.library_uuid)""",
        (held_on,),
    )
