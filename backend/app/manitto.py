"""신입 교사 웰컴 마니또. 바로 앞에 들어온 교사가 새 교사를 맞이한다."""

from datetime import datetime, time, timedelta

from app.alerts import schedule
from app.auth import Teacher
from app.db import Conn, Row
from app.deps import Refused
from app.sources import KST

MEET_BEFORE = timedelta(minutes=10)
REMIND_BEFORE = timedelta(hours=1)


def connect(conn: Conn, teacher_id: int, worship: time, now: datetime) -> None:
    pair = conn.execute(
        """select n.name as newcomer, n.first_sunday, m.id as manito_id, m.name as manito
           from teachers n join lateral (
             select id, name from teachers
             where id <> n.id and active and role <> 'tablet' order by first_sunday desc nulls last, id desc limit 1
           ) m on true where n.id = %s and n.first_sunday is not null""",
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
    starts = datetime.combine(pair["first_sunday"], worship, KST)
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
        """select t.id, t.name, t.first_sunday from manittos m join teachers t on t.id = m.teacher_id
           where m.manito_id = %s and m.greeted_at is null order by t.first_sunday""",
        (me.id,),
    ).fetchall()


def greet(conn: Conn, teacher_id: int, me: Teacher) -> None:
    done = conn.execute(
        "update manittos set greeted_at = coalesce(greeted_at, now()) where teacher_id = %s and manito_id = %s",
        (teacher_id, me.id),
    )
    if done.rowcount == 0:
        raise Refused("내가 맡은 신입 선생님이 아닙니다.")
