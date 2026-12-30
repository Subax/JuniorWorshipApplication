"""새 친구 환영. 등록하면 주차별 과정이 생기고, 교사가 확인을 누르면 다음 주차가 시작된다."""

from app.db import Conn, Row
from app.deps import Refused
from app.textbook import Week


def journeys(conn: Conn, weeks: list[Week]) -> list[Row]:
    rows = conn.execute(
        """select n.student_id as id, s.name, n.since, m.name as mate,
                  (select count(*)::int from welcome_weeks w where w.student_id = n.student_id) as done
           from newcomers n join students s on s.id = n.student_id left join students m on m.id = n.mate_id
           where n.mate_id is null and s.archived_on is null order by n.since desc, s.name"""
    ).fetchall()
    for row in rows:
        row["weeks"] = [{"title": week.title, "guide": week.guide} for week in weeks]
    return rows


def start_week(conn: Conn, student_id: int, week: int, teacher_id: int, total: int) -> None:
    done = _done(conn, student_id)
    if week != done + 1 or week > total:
        raise Refused("앞 주차부터 차례로 시작해 주세요.")
    conn.execute(
        "insert into welcome_weeks (student_id, week, teacher_id) values (%s, %s, %s)", (student_id, week, teacher_id)
    )


def undo_week(conn: Conn, student_id: int, week: int) -> None:
    if week != _done(conn, student_id):
        raise Refused("마지막으로 시작한 주차만 되돌릴 수 있습니다.")
    conn.execute("delete from welcome_weeks where student_id = %s and week = %s", (student_id, week))


def mate_candidates(conn: Conn, year: int, top_grade: int) -> list[Row]:
    """최고 학년 학생. 메이트를 적게 맡은 학생이 먼저 나온다."""
    return conn.execute(
        """select s.id, s.name, count(n.student_id)::int as mates from students s left join newcomers n on n.mate_id = s.id
           where s.first_grade_year = %s and s.archived_on is null group by s.id order by mates, s.name, s.id""",
        (year - top_grade + 1,),
    ).fetchall()


def connect_mate(conn: Conn, student_id: int, mate_id: int, total: int) -> None:
    if _done(conn, student_id) < total:
        raise Refused(f"{total}주 환영 과정을 마친 뒤 메이트를 연결할 수 있습니다.")
    if student_id == mate_id:
        raise Refused("다른 학생을 선택해 주세요.")
    conn.execute("update newcomers set mate_id = %s where student_id = %s", (mate_id, student_id))


def _done(conn: Conn, student_id: int) -> int:
    row = conn.execute("select student_id from newcomers where student_id = %s for update", (student_id,)).fetchone()
    if row is None:
        raise Refused("새 친구 명단에 없는 학생입니다.")
    count = conn.execute("select count(*)::int as n from welcome_weeks where student_id = %s", (student_id,)).fetchone()
    assert count is not None
    return int(count["n"])
