"""안전 카드와 사고 기록. 값은 아이 문서에서 읽고, 사고 기록은 고치지 않고 정정 기록을 더한다."""

from datetime import date, datetime
from typing import Any

import psycopg
from pydantic import AwareDatetime

from app import children
from app.auth import Teacher
from app.db import Conn, Row
from app.forms import Form, Refused

SAFETY_FIELDS = tuple(children.Safety.model_fields)
BASIC_FIELDS = ("guardian", "phone")


class Incident(Form):
    happened_at: AwareDatetime
    place: children.Line
    what: children.Paragraph
    action: children.Paragraph
    guardian_told: bool


class Correction(Incident):
    reason: children.Line


def roster(conn: Conn, day: date, mine: list[int]) -> list[Row]:
    """아이를 찾는 목록. mine은 먼저 보여 줄 반이다. 연락처와 나머지 칸은 카드를 연 아이의 것만 보낸다."""
    return conn.execute(
        """select s.id, s.name, %s - s.first_grade_year + 1 as grade, k.name as class_name, coalesce(s.class_id = any(%s), false) as mine,
                  (select r.body -> 'safety' -> 'allergies' from personal.child_revisions r
                   where r.student_id = s.id order by r.revision desc limit 1) as allergies
           from students s left join classes k on k.id = s.class_id
           where s.archived_on is null order by mine desc, k.name nulls last, s.name, s.id""",
        (day.year, mine),
    ).fetchall()


def card(conn: Conn, student_id: int) -> dict[str, Any]:
    """안전 카드의 값. null은 묻지 않은 것, 빈 목록은 없음이다."""
    return _card(children.current(conn, student_id)[1])


def _card(document: children.ChildDocument) -> dict[str, Any]:
    card = document.safety.model_dump() | {name: getattr(document.basic, name) for name in BASIC_FIELDS}
    titles = {**children.Safety.model_fields, **children.Basic.model_fields}
    return card | {"missing": [str(titles[name].title) for name in (*SAFETY_FIELDS, *BASIC_FIELDS) if card[name] is None]}


def record(conn: Conn, student_id: int, given: Incident, me: Teacher, now: datetime, corrects: int | None = None) -> int:
    if given.happened_at > now:
        raise Refused("지금보다 뒤의 시각은 입력할 수 없습니다.")
    try:
        row = conn.execute(
            """insert into personal.incidents (student_id, happened_at, place, what, action, guardian_told, corrects, reason, teacher_id)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (
                student_id, given.happened_at, given.place, given.what, given.action, given.guardian_told, corrects,
                given.reason if isinstance(given, Correction) else None, me.id,
            ),
        ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise Refused("그사이 다른 선생님이 정정했습니다. 최신 기록을 정정해 주세요.") from None
    assert row is not None
    return int(row["id"])


def incidents(conn: Conn, student_id: int) -> list[Row]:
    """최신 내용이 먼저 나오고, 정정하기 전의 내용은 earlier에 남는다."""
    rows = conn.execute(
        """select i.id, i.happened_at, i.place, i.what, i.action, i.guardian_told, i.corrects, i.reason, i.recorded_at, i.teacher_id, t.name as teacher
           from personal.incidents i join teachers t on t.id = i.teacher_id where i.student_id = %s order by i.id""",
        (student_id,),
    ).fetchall()
    latest: dict[int, Row] = {}
    for row in rows:
        before = latest.pop(row["corrects"]) if row["corrects"] is not None else None
        row["earlier"] = [{name: value for name, value in before.items() if name != "earlier"}, *before["earlier"]] if before else []
        latest[row["id"]] = row
    return sorted(latest.values(), key=lambda row: (row["happened_at"], row["id"]), reverse=True)


def found(conn: Conn, incident_id: int) -> Row | None:
    """그 기록의 아이와, 기록을 남긴 선생님."""
    return conn.execute("select student_id, teacher_id from personal.incidents where id = %s", (incident_id,)).fetchone()
