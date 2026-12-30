"""행사 페이지의 숫자. 날짜, 장소, 인원, 끼니, 비용은 앱 기록에서만 채우고, 문장에 적힌 숫자를 기록과 비교한다."""

import importlib
import re
from datetime import date
from typing import Any

from app.db import Conn, Row
from app.forms import Refused


def event_record(conn: Conn, event_id: int) -> Row:
    """행사 모듈이 모은 기록. 그 모듈이 없으면 행사의 이름과 날짜만 쓴다."""
    event = conn.execute("select * from events where id = %s", (event_id,)).fetchone()
    if event is None:
        raise Refused("행사를 찾을 수 없습니다.")
    try:
        module = importlib.import_module("app.event_record")
    except ModuleNotFoundError:
        return {"name": event["name"], "starts_on": event["held_on"]}
    found: Row = module.record(conn, event_id)
    return found


def facts(record: Row) -> dict[str, Any]:
    """페이지에 저장하는 모양. 없는 값은 None이나 빈 목록이다."""
    people, cost = record.get("people") or {}, record.get("cost") or {}
    starts, ends = _day(record.get("starts_on")), _day(record.get("ends_on"))
    kinds = cost.get("by_kind") or {}
    if isinstance(kinds, list):
        kinds = {each["kind"]: each.get("spent", each.get("amount", 0)) for each in kinds}
    return {
        "starts_on": starts,
        "ends_on": ends or starts,
        "place": record.get("place") or None,
        "people": {"children": people.get("children"), "teachers": people.get("teachers")},
        "meals": [{"name": str(each["name"]), "count": int(each["count"])} for each in record.get("meals") or []],
        "cost": {
            "income": cost.get("income"), "spent": cost.get("spent"),
            "by_kind": [{"kind": str(kind), "spent": int(spent)} for kind, spent in kinds.items()],
        },
    }


def _day(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, date) else str(value) if value else None


def rows(found: dict[str, Any]) -> list[tuple[str, str]]:
    """요약 상자의 (항목, 값)."""
    starts, ends = found["starts_on"], found["ends_on"]
    people, cost = found["people"], found["cost"]
    counts = [f"{name} {people[key]}명" for key, name in (("children", "아이"), ("teachers", "선생님")) if people[key] is not None]
    money = [f"{name} {cost[key]:,}원" for key, name in (("income", "수입"), ("spent", "지출")) if cost[key] is not None]
    return [
        (name, value)
        for name, value in (
            ("날짜", starts if starts == ends else f"{starts}부터 {ends}까지"),
            ("장소", found["place"]),
            ("인원", ", ".join(counts)),
            ("끼니", ", ".join(f"{meal['name']} {meal['count']}명" for meal in found["meals"])),
            ("비용", ", ".join(money)),
            ("지출 내역", ", ".join(f"{each['kind']} {each['spent']:,}원" for each in cost["by_kind"])),
        )
        if value
    ]


# 글 속의 숫자


Number = tuple[int, str]
"""(값, 단위). 단위가 없으면 빈 글자."""

_WRITTEN = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(만|천)?\s*(명|원|끼|년(?!생)|월|일)?")
_DAY = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_TENS = {"열": 10, "스물": 20, "스무": 20, "서른": 30, "마흔": 40, "쉰": 50, "예순": 60, "일흔": 70, "여든": 80, "아흔": 90}
_ONES = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_NATIVE = re.compile(rf"(?<![가-힣])(?=[가-힣])({'|'.join(_TENS)})?({'|'.join(_ONES)})?\s*(명|끼)")
_SINO = re.compile(r"(?<![가-힣\d])(?<!\d\s)([일이삼사오육칠팔구십백천만]{2,8}\s*|[일이삼사오육칠팔구십백천만]\s+)(명|원|끼)")
"""한 글자 뒤에 바로 붙은 말('사명', '구원')은 숫자로 보지 않는다."""


def numbers(text: str) -> set[Number]:
    found: set[Number] = set()
    for year, month, day in _DAY.findall(text):
        found |= {(int(year), "년"), (int(month), "월"), (int(day), "일")}
    for digits, scale, unit in _WRITTEN.findall(_DAY.sub(" ", text)):
        value = float(digits.replace(",", "")) * {"만": 10_000, "천": 1_000, "": 1}[scale]
        found.add((round(value), unit))
    for tens, ones, unit in _NATIVE.findall(text):
        if tens or ones:
            found.add((_TENS.get(tens, 0) + _ONES.get(ones, 0), unit))
    for letters, unit in _SINO.findall(text):
        found.add((_sino(letters.strip()), unit))
    return found


def _sino(letters: str) -> int:
    whole = part = digit = 0
    for letter in letters:
        if letter in "일이삼사오육칠팔구":
            digit = "일이삼사오육칠팔구".index(letter) + 1
        elif letter == "만":
            whole, part, digit = (part + digit or 1) * 10_000, 0, 0
        else:
            part, digit = part + (digit or 1) * {"십": 10, "백": 100, "천": 1_000}[letter], 0
    return whole + part + digit


FACT_UNITS = ("명", "원", "끼", "년", "월", "일")


def known(found: dict[str, Any]) -> set[Number]:
    """앱 기록에 있는 숫자. 모두 합친 인원과 며칠 동안인지도 넣는다."""
    known = numbers(" ".join(value for _, value in rows(found)))
    people = found["people"]
    if None not in (people["children"], people["teachers"]):
        known.add((people["children"] + people["teachers"], "명"))
    if found["starts_on"]:
        known.add(((date.fromisoformat(found["ends_on"]) - date.fromisoformat(found["starts_on"])).days + 1, "일"))
    known.add((len(found["meals"]), "끼"))
    return known


def differs(text: str, found: dict[str, Any] | None, sources: list[str]) -> bool:
    """문장의 숫자가 앱 기록과 다른지. 기록에 없는 종류의 숫자는 문장의 근거에 같은 숫자가 있어야 한다."""
    recorded = known(found) if found else set()
    written = set().union(*(numbers(source) for source in sources))
    return any(each not in (recorded if found and each[1] in FACT_UNITS else written) for each in numbers(text))
