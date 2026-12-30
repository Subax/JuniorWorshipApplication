from datetime import date, datetime, time
from typing import Literal

from app.db import Conn, Row

State = Literal["on_time", "late", "absent"]


def sheet(conn: Conn, held_on: date, grades: range, teacher_id: int) -> list[Row]:
    """그날의 학년으로 정렬한 출석부. state가 null이면 아직 입력하지 않은 학생. mine은 담임을 맡은 반."""
    return conn.execute(
        """select s.id, s.name, g.grade, a.arrived_at, t.score as attitude, c.name as class_name,
                  exists (select 1 from class_teachers m where m.class_id = s.class_id and m.teacher_id = %(me)s) as mine,
                  case when a.late then 'late' when not a.late then 'on_time' when x.held_on is not null then 'absent' end as state
           from students s
           cross join lateral (select %(year)s - s.first_grade_year + 1 as grade) g
           left join attendance a on a.student_id = s.id and a.held_on = %(day)s
           left join absences x on x.student_id = s.id and x.held_on = %(day)s
           left join classes c on c.id = s.class_id
           left join attitudes t on t.student_id = s.id and t.held_on = %(day)s
           where g.grade between %(low)s and %(high)s and s.archived_on is null order by g.grade, s.name, s.id""",
        {"year": held_on.year, "day": held_on, "low": grades[0], "high": grades[-1], "me": teacher_id},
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
