from datetime import date, datetime, time
from typing import Any, Literal

from fastapi import HTTPException

from app.children import Changed
from app.db import Conn, Row

State = Literal["on_time", "late", "absent"]


def sheet(conn: Conn, held_on: date, grades: range, teacher_id: int, covers: bool = False) -> list[Row]:
    """그날의 학년으로 정렬한 출석부. state가 null이면 아직 입력하지 않은 학생.

    mine은 담임을 맡은 반. covers이면 그날 대타로 맡은 반도 포함한다.
    """
    return conn.execute(
        """select s.id, s.name, g.grade, a.arrived_at, t.score as attitude, c.name as class_name,
                  exists (select 1 from class_teachers m where m.class_id = s.class_id and m.teacher_id = %(me)s)
                    or (%(covers)s and exists (
                      select 1 from class_covers v where v.class_id = s.class_id and v.taken_by = %(me)s and v.held_on = %(day)s)) as mine,
                  case when a.late then 'late' when not a.late then 'on_time' when x.held_on is not null then 'absent' end as state
           from students s
           cross join lateral (select %(year)s - s.first_grade_year + 1 as grade) g
           left join attendance a on a.student_id = s.id and a.held_on = %(day)s
           left join absences x on x.student_id = s.id and x.held_on = %(day)s
           left join classes c on c.id = s.class_id
           left join attitudes t on t.student_id = s.id and t.held_on = %(day)s
           where g.grade between %(low)s and %(high)s and s.archived_on is null order by g.grade, s.name, s.id""",
        {"year": held_on.year, "day": held_on, "low": grades[0], "high": grades[-1], "me": teacher_id, "covers": covers},
    ).fetchall()


def arrive(conn: Conn, student_id: int, now: datetime, starts_at: time) -> bool:
    """처음 누른 시각만 기록한다. 지각이면 True."""
    conn.execute(
        """insert into attendance (student_id, held_on, late, arrived_at) values (%s, %s, %s, %s)
           on conflict do nothing""",
        (student_id, now.date(), now.time() > starts_at, now),
    )
    conn.execute("delete from absences where student_id = %s and held_on = %s", (student_id, now.date()))
    row = conn.execute(
        "select late from attendance where student_id = %s and held_on = %s", (student_id, now.date())
    ).fetchone()
    assert row is not None
    return bool(row["late"])


def expect(conn: Conn, student_id: int, held_on: date, what: Literal["state", "attitude"], before: Any, after: Any) -> None:
    """지금 값이 before가 아니면 저장하지 않고 Changed로 알린다. 이미 after이면 그대로 둔다."""
    # 같은 아이의 값을 확인하고 저장하는 사이에 다른 저장이 끼어들지 못하게 한다.
    row = conn.execute(
        """select case when a.late then 'late' when not a.late then 'on_time' when x.held_on is not null then 'absent' end as state,
                  t.score as attitude
           from students s left join attendance a on a.student_id = s.id and a.held_on = %(day)s
           left join absences x on x.student_id = s.id and x.held_on = %(day)s
           left join attitudes t on t.student_id = s.id and t.held_on = %(day)s
           where s.id = %(id)s for update of s""",
        {"day": held_on, "id": student_id},
    ).fetchone()
    if row is None:
        raise HTTPException(404, "명단에 없는 아이라 저장하지 못했습니다.")
    if row[what] not in (before, after):
        raise Changed(row[what])


def correct(conn: Conn, student_id: int, held_on: date, state: State | None) -> None:
    """state가 None이면 입력하지 않은 상태로 되돌린다."""
    if state in (None, "absent"):
        conn.execute("delete from attendance where student_id = %s and held_on = %s", (student_id, held_on))
    if state != "absent":
        conn.execute("delete from absences where student_id = %s and held_on = %s", (student_id, held_on))
    if state is None:
        return
    if state == "absent":
        conn.execute("insert into absences values (%s, %s) on conflict do nothing", (student_id, held_on))
        return
    conn.execute(
        """insert into attendance (student_id, held_on, late) values (%s, %s, %s)
           on conflict (student_id, held_on) do update set late = excluded.late""",
        (student_id, held_on, state == "late"),
    )
