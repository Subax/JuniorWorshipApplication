"""신입 교사 웰컴 마니또. 바로 앞에 들어온 교사가 새 교사를 맞이한다."""

from datetime import date, datetime, time, timedelta

from app.alerts import schedule
from app.auth import Teacher
from app.db import Conn, Row
from app.deps import Refused, today
from app.folders import upcoming_sunday
from app.sources import KST

MEET_BEFORE = timedelta(minutes=10)
REMIND_BEFORE = timedelta(hours=1)


def connect(conn: Conn, teacher_id: int, worship: time, now: datetime) -> None:
    pair = conn.execute(
        """select n.name as newcomer, n.serves_from, m.id as manito_id, m.name as manito
           from teachers n join lateral (
             select id, name from teachers
             where id <> n.id and active and role <> 'tablet' order by serves_from desc nulls last, id desc limit 1
           ) m on true where n.id = %s and n.serves_from is not null""",
        (teacher_id,),
    ).fetchone()
    if pair is None:
        return
    conn.execute("insert into manittos (teacher_id, manito_id) values (%s, %s)", (teacher_id, pair["manito_id"]))
    names = {pair["manito_id"]: (pair["manito"], pair["newcomer"]), teacher_id: (pair["newcomer"], pair["manito"])}
    schedule(
        conn,
        f"manito-hello:{teacher_id}",
        pair["manito_id"],
        "manito_hello",
        {"이름": pair["manito"], "신입교사": pair["newcomer"]},
        now,
    )
    _plan_meeting(conn, teacher_id, pair["serves_from"], worship, names)


def move(conn: Conn, teacher_id: int, serves_from: date | None, worship: time) -> None:
    """사역 시작일이 바뀌면 만나는 시각의 알림도 옮긴다. 이미 보낸 알림은 그대로 둔다."""
    conn.execute(
        "delete from alerts where state = 'waiting' and key like %s", (f"manito-meet:{teacher_id}:%",)
    )
    pair = conn.execute(
        """select n.name as newcomer, m.id as manito_id, m.name as manito from manittos p
           join teachers n on n.id = p.teacher_id join teachers m on m.id = p.manito_id where p.teacher_id = %s""",
        (teacher_id,),
    ).fetchone()
    if pair is not None and serves_from is not None and serves_from >= today():
        names = {pair["manito_id"]: (pair["manito"], pair["newcomer"]), teacher_id: (pair["newcomer"], pair["manito"])}
        _plan_meeting(conn, teacher_id, serves_from, worship, names)


def _plan_meeting(conn: Conn, teacher_id: int, serves_from: date, worship: time, names: dict[int, tuple[str, str]]) -> None:
    starts = datetime.combine(upcoming_sunday(serves_from), worship, KST)
    for person, (name, other) in names.items():
        schedule(
            conn,
            f"manito-meet:{teacher_id}:{person}",
            person,
            "manito_meet",
            {"이름": name, "상대": other, "시각": f"{starts - MEET_BEFORE:%H:%M}"},
            starts - REMIND_BEFORE,
        )


def mine(conn: Conn, me: Teacher) -> list[Row]:
    """내가 맞이할 신입 교사 중 아직 안부를 전하지 않은 사람."""
    return conn.execute(
        """select t.id, t.name, t.serves_from from manittos m join teachers t on t.id = m.teacher_id
           where m.manito_id = %s and m.greeted_at is null order by t.serves_from""",
        (me.id,),
    ).fetchall()


def greet(conn: Conn, teacher_id: int, me: Teacher) -> None:
    done = conn.execute(
        "update manittos set greeted_at = coalesce(greeted_at, now()) where teacher_id = %s and manito_id = %s",
        (teacher_id, me.id),
    )
    if done.rowcount == 0:
        raise Refused("내가 맡은 신입 선생님이 아닙니다.")
