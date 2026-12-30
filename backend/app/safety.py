"""안전 카드와 사고 기록. 값은 아이 문서에서 읽고, 사고 기록은 고치지 않고 정정 기록을 더한다."""

from datetime import date, datetime
from typing import Any

import psycopg
from pydantic import AwareDatetime

from app import children, permissions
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


def cards(conn: Conn, me: Teacher, day: date, covers: bool, student_id: int | None = None) -> list[dict[str, Any]]:
    """이 선생님이 문서를 열 수 있는 아이의 카드. covers이면 그날 대타로 맡은 반도 넣는다(cover가 True인 카드).

    null은 묻지 않은 것, 빈 목록은 없음이다.
    """
    rows = conn.execute(
        """select id, name, grade, class_name, not opens as cover from (
             select s.id, s.name, %(year)s - s.first_grade_year + 1 as grade, k.name as class_name, s.class_id,
                    %(everyone)s or exists (select 1 from class_teachers h where h.class_id = s.class_id and h.teacher_id = %(me)s) as opens
             from students s left join classes k on k.id = s.class_id
             where s.archived_on is null and (%(one)s::bigint is null or s.id = %(one)s)) r
           where opens or (%(covers)s and exists (
             select 1 from class_covers c where c.class_id = r.class_id and c.taken_by = %(me)s and c.held_on = %(day)s))
           order by class_name nulls last, name, id""",
        {
            "year": day.year, "day": day, "covers": covers, "one": student_id, "everyone": permissions.opens_every_child(me), "me": me.id,
        },
    ).fetchall()
    return [row | _card(children.current(conn, row["id"])[1]) for row in rows]


def _card(document: children.ChildDocument) -> dict[str, Any]:
    card = document.safety.model_dump() | {name: getattr(document.basic, name) for name in BASIC_FIELDS}
    titles = {**children.Safety.model_fields, **children.Basic.model_fields}
    return card | {"missing": [str(titles[name].title) for name in (*SAFETY_FIELDS, *BASIC_FIELDS) if card[name] is None]}


def record(conn: Conn, student_id: int, given: Incident, me: Teacher, now: datetime, corrects: int | None = None) -> int:
    if given.happened_at > now:
        raise Refused("지금까지의 시각만 입력이 가능합니다.")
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
        raise Refused("그 사이 다른 선생님이 정정했습니다. 최신 기록을 정정해 주세요.") from None
    assert row is not None
    return int(row["id"])


def incidents(conn: Conn, student_id: int) -> list[Row]:
    """최신 내용이 먼저 나오고, 정정하기 전의 내용은 earlier에 남는다."""
    rows = conn.execute(
        """select i.id, i.happened_at, i.place, i.what, i.action, i.guardian_told, i.corrects, i.reason, i.recorded_at, t.name as teacher
           from personal.incidents i join teachers t on t.id = i.teacher_id where i.student_id = %s order by i.id""",
        (student_id,),
    ).fetchall()
    latest: dict[int, Row] = {}
    for row in rows:
        before = latest.pop(row["corrects"]) if row["corrects"] is not None else None
        row["earlier"] = [{name: value for name, value in before.items() if name != "earlier"}, *before["earlier"]] if before else []
        latest[row["id"]] = row
    return sorted(latest.values(), key=lambda row: (row["happened_at"], row["id"]), reverse=True)


def owner(conn: Conn, incident_id: int) -> int | None:
    row = conn.execute("select student_id from personal.incidents where id = %s", (incident_id,)).fetchone()
    return int(row["student_id"]) if row else None
