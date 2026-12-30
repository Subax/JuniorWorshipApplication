"""월말 시상식. 앱이 후보를 모으고 관리자가 수상자를 확정한다."""

from datetime import date
from typing import Any

from pydantic import BaseModel

from app.config import Church
from app.db import Conn


class Winner(BaseModel):
    kind: str
    """설정의 시상 종류."""
    student_id: int


def set_attitude(conn: Conn, student_id: int, held_on: date, score: int | None, teacher_id: int) -> None:
    if score is None:
        conn.execute("delete from attitudes where student_id = %s and held_on = %s", (student_id, held_on))
        return
    conn.execute(
        """insert into attitudes (student_id, held_on, score, teacher_id) values (%s, %s, %s, %s)
           on conflict (student_id, held_on) do update set score = excluded.score, teacher_id = excluded.teacher_id""",
        (student_id, held_on, score, teacher_id),
    )


def ballot(conn: Conn, month: date, church: Church) -> dict[str, Any]:
    """출석이 한 건이라도 기록된 주일만 센다. 태도상은 절반 이상 기록된 학생 중 평균이 높은 5명."""
    rows = conn.execute(
        """with sundays as (
             select distinct held_on from attendance
             where held_on >= %(month)s and held_on < %(month)s + interval '1 month' and extract(isodow from held_on) = 7
           ), total as (select count(*) as n from sundays)
           select s.id, s.name, total.n::int as sundays, count(a.held_on)::int as came,
                  (count(*) filter (where a.late))::int as late,
                  count(t.score)::int as scored, avg(t.score)::float as average
           from students s cross join total cross join sundays d
           left join attendance a on a.student_id = s.id and a.held_on = d.held_on
           left join attitudes t on t.student_id = s.id and t.held_on = d.held_on
           where s.archived_on is null group by s.id, total.n order by s.name, s.id""",
        {"month": month},
    ).fetchall()
    present = [row for row in rows if row["came"] == row["sundays"]]
    judged = [row for row in rows if row["scored"] * 2 >= row["sundays"] and row["scored"] > 0]
    best = sorted(judged, key=lambda row: (-row["average"], -row["scored"], row["name"]))[:5]

    def people(group: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{"id": row["id"], "name": row["name"]} for row in group]

    winners = conn.execute(
        """select w.kind, s.id, s.name from awards w join students s on s.id = w.student_id
           where w.month = %s order by s.name, s.id""",
        (month,),
    ).fetchall()
    won = {winner["kind"] for winner in winners}
    by_hand = {award.id: people(rows) for award in church.awards if award.rule == "choice"}
    return {
        # 사용을 중지한 시상도 이 달에 수상자가 있으면 보여 준다.
        "kinds": [award for award in church.awards if award.used or award.id in won],
        "sundays": rows[0]["sundays"] if rows else 0,
        "candidates": {
            "perfect": people(present),
            "on_time": people([row for row in present if row["late"] == 0]),
            "attitude": people(best),
            **by_hand,
        },
        "winners": winners,
    }


def decide(conn: Conn, month: date, winners: list[Winner]) -> None:
    conn.execute("delete from awards where month = %s", (month,))
    for winner in winners:
        conn.execute(
            "insert into awards (month, kind, student_id) values (%s, %s, %s) on conflict do nothing",
            (month, winner.kind, winner.student_id),
        )
