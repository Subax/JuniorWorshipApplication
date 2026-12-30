"""새 친구 환영. 등록하면 주차별 과정이 생긴다. 교사가 시작을 누르고, 마치면 완료한 선생님을 남긴다."""

from app.db import Conn, Row
from app.deps import Refused
from app.textbook import Week


def journeys(conn: Conn, weeks: list[Week]) -> list[Row]:
    """진행 중인 새 친구. records는 완료했거나 시작한 주차의 기록이다."""
    return _journeys(conn, weeks, "n.mate_id is null")


def finished(conn: Conn, weeks: list[Week]) -> list[Row]:
    """메이트까지 연결한 친구. 누가 가르쳤는지 나중에도 확인한다."""
    return _journeys(conn, weeks, "n.mate_id is not null")


def _journeys(conn: Conn, weeks: list[Week], which: str) -> list[Row]:
    rows = conn.execute(
        f"""select n.student_id as id, s.name, n.since, m.name as mate,
                  (select count(w.completed_at)::int from welcome_weeks w where w.student_id = n.student_id) as done
           from newcomers n join students s on s.id = n.student_id left join students m on m.id = n.mate_id
           where {which} and s.archived_on is null order by n.since desc, s.name, s.id"""
    ).fetchall()
    records: dict[int, list[Row]] = {row["id"]: [] for row in rows}
    for record in conn.execute(
        """select w.student_id, w.week, w.started_at, w.completed_at, w.completer, w.on_tablet, t.name as account, t.login_id
           from welcome_weeks w left join teachers t on t.id = w.completed_by where w.student_id = any(%s) order by w.week""",
        (list(records),),
    ).fetchall():
        records[record.pop("student_id")].append(record)
    for row in rows:
        row["weeks"] = [{"title": week.title, "guide": week.guide} for week in weeks]
        row["records"] = records[row["id"]]
    return rows


def in_course(conn: Conn, total: int) -> list[Row]:
    """공용 태블릿에서 고를 친구. 아직 마치지 않은 주차가 있는 친구만 나온다."""
    return conn.execute(
        """select n.student_id as id, s.name, count(w.completed_at)::int as done
           from newcomers n join students s on s.id = n.student_id left join welcome_weeks w on w.student_id = n.student_id
           where n.mate_id is null and s.archived_on is null group by n.student_id, s.name having count(w.completed_at) < %s
           order by s.name, n.student_id""",
        (total,),
    ).fetchall()


def start_week(conn: Conn, student_id: int, week: int, teacher_id: int, total: int) -> None:
    if week != _done(conn, student_id) + 1 or week > total:
        raise Refused("앞 주차부터 차례로 시작해 주세요.")
    conn.execute(
        "insert into welcome_weeks (student_id, week, teacher_id) values (%s, %s, %s) on conflict do nothing",
        (student_id, week, teacher_id),
    )


def undo_week(conn: Conn, student_id: int, week: int) -> None:
    if week != _done(conn, student_id) + 1:
        raise Refused("완료하지 않은 주차의 시작만 취소할 수 있습니다.")
    conn.execute("delete from welcome_weeks where student_id = %s and week = %s", (student_id, week))


def complete_week(
    conn: Conn, student_id: int, week: int, total: int, account_id: int, completer: str, *, on_tablet: bool
) -> None:
    """시작을 누르지 않고 수업했으면 완료할 때 함께 시작한 것으로 남긴다."""
    done = _done(conn, student_id)
    if week <= done:
        raise Refused(f"{week}주차는 이미 완료했습니다.")
    if week != done + 1 or week > total:
        raise Refused("앞 주차부터 차례로 완료해 주세요.")
    conn.execute(
        """insert into welcome_weeks (student_id, week, teacher_id, completed_at, completed_by, completer, on_tablet)
             values (%(student)s, %(week)s, %(account)s, now(), %(account)s, %(completer)s, %(on_tablet)s)
           on conflict (student_id, week) do update set completed_at = excluded.completed_at, completed_by = excluded.completed_by,
             completer = excluded.completer, on_tablet = excluded.on_tablet""",
        {"student": student_id, "week": week, "account": account_id, "completer": completer, "on_tablet": on_tablet},
    )


def reopen_week(conn: Conn, student_id: int, week: int) -> None:
    """잘못 누른 완료를 취소한다. 다음 주차를 시작했으면 그 시작을 먼저 취소한다."""
    if week != _done(conn, student_id) or conn.execute(
        "select 1 from welcome_weeks where student_id = %s and week > %s", (student_id, week)
    ).fetchone():
        raise Refused("마지막으로 완료한 주차만 취소할 수 있습니다.")
    if conn.execute("select 1 from newcomers where student_id = %s and mate_id is not null", (student_id,)).fetchone():
        raise Refused("메이트를 연결한 친구의 과정은 취소할 수 없습니다.")
    conn.execute(
        """update welcome_weeks set completed_at = null, completed_by = null, completer = null, on_tablet = false
           where student_id = %s and week = %s""",
        (student_id, week),
    )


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
    count = conn.execute("select count(completed_at)::int as n from welcome_weeks where student_id = %s", (student_id,)).fetchone()
    assert count is not None
    return int(count["n"])
