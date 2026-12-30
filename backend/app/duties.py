"""기도와 광고 순서. 가장 오래 쉰 교사부터 자동으로 편성한다."""

from datetime import date, datetime, time, timedelta
from typing import Literal, get_args

from app.alerts import schedule
from app.auth import Teacher
from app.db import Conn, Row
from app.deps import Refused
from app.folders import upcoming_sunday
from app.sources import KST

Kind = Literal["prayer", "notice"]
LABELS: dict[Kind, str] = {"prayer": "기도", "notice": "광고"}
WEEKS_AHEAD = 6
THURSDAY, SATURDAY = 3, 5


def hold(conn: Conn) -> None:
    """일정을 바꾸는 요청을 차례로 처리한다."""
    conn.execute("select pg_advisory_xact_lock(7313)")


def fill(conn: Conn, today: date) -> None:
    hold(conn)
    first = upcoming_sunday(today)
    for week in range(WEEKS_AHEAD):
        for kind in get_args(Kind):
            conn.execute(
                """insert into duties (held_on, kind, teacher_id)
                   select %(day)s, %(kind)s, t.id from teachers t
                   where t.active and t.serves and t.role <> 'tablet' and %(day)s between coalesce(t.serves_from, %(day)s) and coalesce(t.serves_until, %(day)s)
                     and not exists (select 1 from away_days a where a.teacher_id = t.id and a.held_on = %(day)s)
                     and not exists (select 1 from duties d where d.held_on = %(day)s and d.kind = %(kind)s)
                   order by exists (select 1 from duties d where d.held_on = %(day)s and d.teacher_id = t.id),
                     (select max(d.held_on) from duties d where d.teacher_id = t.id and d.kind = %(kind)s) nulls first,
                     (select max(d.held_on) from duties d where d.teacher_id = t.id) nulls first,
                     t.id
                   limit 1""",
                {"day": first + timedelta(weeks=week), "kind": kind},
            )


def coming(conn: Conn, today: date) -> list[Row]:
    return conn.execute(
        """select d.held_on, d.kind, d.teacher_id, t.name as teacher, d.swap_wanted
           from duties d join teachers t on t.id = d.teacher_id
           where d.held_on >= %s order by d.held_on, d.kind desc""",
        (today,),
    ).fetchall()


def ask_swap(conn: Conn, held_on: date, kind: Kind, me: Teacher, wanted: bool) -> None:
    changed = conn.execute(
        "update duties set swap_wanted = %s where held_on = %s and kind = %s and teacher_id = %s",
        (wanted, held_on, kind, me.id),
    )
    if changed.rowcount == 0:
        raise Refused("내 순서만 교체를 요청할 수 있습니다.")


def comes(conn: Conn, held_on: date, me: Teacher) -> None:
    if conn.execute("select 1 from teachers where id = %s and %s not between coalesce(serves_from, %s) and coalesce(serves_until, %s)",
                    (me.id, held_on, held_on, held_on)).fetchone():
        raise Refused("사역 기간이 아닌 주일입니다. 관리자에게 확인해 주세요.")
    if conn.execute("select 1 from away_days where teacher_id = %s and held_on = %s", (me.id, held_on)).fetchone():
        raise Refused("못 오는 날로 등록한 주일입니다. 등록을 취소한 뒤 맡아 주세요.")


def take(conn: Conn, held_on: date, kind: Kind, me: Teacher) -> None:
    comes(conn, held_on, me)
    changed = conn.execute(
        """update duties set teacher_id = %s, taken_from = teacher_id, swap_wanted = false
           where held_on = %s and kind = %s and swap_wanted and teacher_id <> %s""",
        (me.id, held_on, kind, me.id),
    )
    if changed.rowcount == 0:
        raise Refused("이미 다른 선생님이 맡았습니다.")


def give_back(conn: Conn, held_on: date, kind: Kind, me: Teacher) -> None:
    """수락의 실행 취소. 넘겨준 선생님의 교체 요청으로 돌아간다."""
    changed = conn.execute(
        """update duties set teacher_id = taken_from, taken_from = null, swap_wanted = true
           where held_on = %s and kind = %s and teacher_id = %s and taken_from is not null and not swap_wanted""",
        (held_on, kind, me.id),
    )
    if changed.rowcount == 0:
        raise Refused("내가 수락한 순서만 취소할 수 있습니다.")


def schedule_reminders(conn: Conn, now: datetime, hour: int) -> None:
    """목요일과 토요일에 이번 주일 순서를 알린다."""
    if now.weekday() not in (THURSDAY, SATURDAY):
        return
    due_at = datetime.combine(now.date(), time(hour), KST)
    for duty in coming(conn, now.date()):
        if duty["held_on"] == upcoming_sunday(now.date()):
            schedule(
                conn,
                f"duty:{duty['held_on']}:{duty['kind']}:{duty['teacher_id']}:{now.date()}",
                duty["teacher_id"],
                "duty",
                {
                    "이름": duty["teacher"],
                    "날짜": f"{duty['held_on'].month}월 {duty['held_on'].day}일",
                    "순서": LABELS[duty["kind"]],
                },
                due_at,
            )
