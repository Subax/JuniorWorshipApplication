from datetime import date, datetime, time
from typing import Literal

from app.db import Conn, Row

State = Literal["on_time", "late"]


def sheet(conn: Conn, held_on: date, grades: range) -> list[Row]:
    """그날의 학년으로 정렬한 출석부. state가 null이면 아직 오지 않은 학생."""
    return conn.execute(
        """select s.id, s.name, g.grade, a.arrived_at, t.score as attitude,
                  case when a.late then 'late' when not a.late then 'on_time' end as state
           from students s
           cross join lateral (select %(year)s - s.first_grade_year + 1 as grade) g
           left join attendance a on a.student_id = s.id and a.held_on = %(day)s
           left join attitudes t on t.student_id = s.id and t.held_on = %(day)s
           where g.grade between %(low)s and %(high)s order by g.grade, s.name, s.id""",
        {"year": held_on.year, "day": held_on, "low": grades[0], "high": grades[-1]},
    ).fetchall()


def arrive(conn: Conn, student_id: int, now: datetime, starts_at: time) -> bool:
    """처음 누른 시각만 기록한다. 지각이면 True."""
    conn.execute(
        """insert into attendance (student_id, held_on, late, arrived_at) values (%s, %s, %s, %s)
           on conflict do nothing""",
        (student_id, now.date(), now.time() > starts_at, now),
    )
    row = conn.execute(
        "select late from attendance where student_id = %s and held_on = %s", (student_id, now.date())
    ).fetchone()
    assert row is not None
    return bool(row["late"])


def correct(conn: Conn, student_id: int, held_on: date, state: State | None) -> None:
    if state is None:
        conn.execute("delete from attendance where student_id = %s and held_on = %s", (student_id, held_on))
        return
    conn.execute(
        """insert into attendance (student_id, held_on, late) values (%s, %s, %s)
           on conflict (student_id, held_on) do update set late = excluded.late""",
        (student_id, held_on, state == "late"),
    )
