"""끝난 행사의 기록 모음. 위키가 이 함수 하나로 자료를 읽는다. 이름과 연락처는 들어 있지 않다."""

from typing import Any

from app import event_costs, event_meals, event_reviews, signups
from app.db import Conn
from app.privacy import NameCheck, name_check

HIDDEN = "○○"


def record(conn: Conn, event_id: int) -> dict[str, Any]:
    """사람이 적은 글에 학생이나 신청자의 이름, 전화번호가 있으면 가린다. 날짜는 '2027-01-22' 형식의 글자이다.

    끈 준비 단계의 자료는 넣지 않는다. 신청을 받지 않은 행사의 아이 수는 0명이 아니라 알 수 없음(None)이다.
    """
    event = signups.event(conn, event_id)
    checks = [name_check(conn), event_reviews.applicant_names(conn, event_id)]
    off = event["off_steps"]
    counts, cost = event_meals.count(conn, event_id), {} if "costs" in off else event_costs.totals(conn, event_id)
    # 한 사람의 답은 한 건으로 묶는다. 위키가 '한 사람만 쓴 내용'을 구분할 수 있고, 누구인지는 알 수 없다.
    reviews = conn.execute(
        """select min(id) as id, json_object_agg(question, text) as said from event_reviews
           where event_id = %s group by teacher_id order by min(id)""",
        (event_id,),
    ).fetchall()
    receipts = [] if "costs" in off else event_costs.receipts(conn, event_id)
    shops = dict.fromkeys((row["shop"], row["kind"]) for row in receipts if row["shop"])
    return {
        "name": _hide(checks, event["name"]),
        "starts_on": event["starts_on"].isoformat(),
        "ends_on": event["ends_on"].isoformat(),
        "place": _hide(checks, event["place"]),
        "people": {"children": None if "signup" in off else len(signups.live(conn, event_id)), "teachers": len(event_meals.teachers(conn, event_id))},
        "meals": [
            {
                "name": f"{meal['day'].month}월 {meal['day'].day}일 {meal['name']}",
                "count": counts[meal["id"]]["children"] + counts[meal["id"]]["teachers"],
            }
            for meal in signups.meals(conn, event_id)
        ],
        "cost": {name: cost[name] for name in ("income", "spent", "by_kind") if name in cost},
        "reviews": [
            {
                "id": row["id"],
                "question": "행사 후기",
                "text": _hide(checks, "\n".join(f"{name}: {row["said"][key]}" for key, name in event_reviews.QUESTIONS.items() if key in row["said"])),
            }
            for row in ([] if "review" in off else reviews)
        ],
        "suppliers": [{"name": _hide(checks, shop), "kind": kind} for shop, kind in shops],
    }


def _hide(checks: list[NameCheck], text: str) -> str:
    for check in checks:
        found = check.find(text)
        for word in sorted([*found.sure, *found.maybe], key=len, reverse=True):
            text = text.replace(word, HIDDEN)
    return text
