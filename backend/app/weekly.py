"""주간 요약. 이름 없는 숫자만 담는다. 아이나 반을 평가하거나 순위를 매기지 않는다."""

from datetime import date, timedelta
from html import escape
from typing import Any

from app import care
from app.config import Church
from app.db import Conn

WEEKS_SHOWN = 4


def summary(conn: Conn, church: Church, sunday: date, today: date) -> dict[str, Any]:
    monday = sunday - timedelta(days=6)
    found = care.look(conn, church, sunday, today=today)
    counted = conn.execute(
        """select (select count(*)::int from care_contacts where kind = 'absence' and contacted_on between %(from)s and %(to)s) as absence_contacts,
                  (select count(*)::int from care_contacts where kind = 'birthday' and contacted_on between %(from)s and %(to)s) as birthday_contacts,
                  (select count(*)::int from newcomers where since between %(from)s and %(to)s) as joined,
                  (select count(*)::int from newcomers n join students s on s.id = n.student_id
                   where n.mate_id is null and s.archived_on is null and n.since <= %(to)s) as in_course""",
        {"from": monday, "to": sunday},
    ).fetchone()
    assert counted is not None
    weeks = [_attendance(conn, church, sunday - timedelta(weeks=number)) for number in range(WEEKS_SHOWN)]
    return {
        "church": church.name,
        "ministry": church.ministry,
        "from": monday,
        "sunday": sunday,
        "attendance": weeks[0],
        "recent": weeks[::-1],
        "newcomers": {"joined": counted["joined"], "in_course": counted["in_course"]},
        "care": {
            "weeks": church.absence_weeks,
            "absent": len(found["absences"]),
            "waiting": sum(child["waiting"] for child in found["absences"]),
            "unclear": len(found["unclear"]),
            "birthdays": len(found["birthdays"]),
            "contacts": counted["absence_contacts"] + counted["birthday_contacts"],
        },
    }


def _attendance(conn: Conn, church: Church, on: date) -> dict[str, Any]:
    """명단은 지금의 명단에서 그날까지 등록했거나 그날의 기록이 있는 아이로 센다. 처음 명단을 등록하기 전 주일은 listed가 False다."""
    row = conn.execute(
        """select count(*)::int as enrolled, count(*) filter (where late is not null)::int as present, count(*) filter (where late)::int as late,
                  count(*) filter (where late is null and absent)::int as absent,
                  count(*) filter (where late is null and not absent)::int as unknown,
                  exists (select 1 from students where created_at::date <= %(on)s) as listed
           from (select s.created_at::date as joined_on, a.late, x.held_on is not null as absent
                 from students s left join attendance a on a.student_id = s.id and a.held_on = %(on)s
                      left join absences x on x.student_id = s.id and x.held_on = %(on)s
                 where s.archived_on is null and %(year)s - s.first_grade_year + 1 between %(low)s and %(high)s) r
           where joined_on <= %(on)s or late is not null or absent""",
        {"on": on, "year": on.year, "low": church.grades[0], "high": church.grades[-1]},
    ).fetchone()
    assert row is not None
    return {"held_on": on, "held": row["present"] > 0, **row}


def page(found: dict[str, Any]) -> str:
    """A4 한 장에 인쇄하는 화면."""

    def day(on: date) -> str:
        return f"{on.month}월 {on.day}일"

    def table(rows: list[tuple[str, str]]) -> str:
        return "<table>" + "".join(f"<tr><th>{name}</th><td>{value}</td></tr>" for name, value in rows) + "</table>"

    now, joined, cared = found["attendance"], found["newcomers"], found["care"]
    attended = [("명단", f"{now['enrolled']}명" if now["listed"] else "명단 없음")]
    if now["held"]:
        attended.append(("출석", f"{now['present']}명 (지각 {now['late']}명 포함)"))
        if now["listed"]:
            attended += [("결석", f"{now['absent']}명"), ("미입력", f"{now['unknown']}명")]
    else:
        attended.append(("출석", "출석 기록 없음"))
    recent = [
        (day(week["held_on"]), f"{week['present']}명" if week["held"] else "기록 없음" if week["listed"] else "명단 없음")
        for week in found["recent"]
    ]
    title = f"{escape(found['church'])} {escape(found['ministry'])} 주간 요약"
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>{title}</title>
<style>
@page {{ size: A4; margin: 18mm }}
body {{ font-family: sans-serif; font-size: 16px; color: #14351A; max-width: 170mm; margin: 0 auto }}
h1 {{ font-size: 24px }} h2 {{ font-size: 18px; margin: 20px 0 6px }}
table {{ width: 100%; border-collapse: collapse }} th, td {{ border-bottom: 1px solid #ccc; padding: 6px; text-align: left }} th {{ width: 45% }}
</style></head><body>
<h1>{title}</h1><p>{found['sunday'].year}년 {day(found['from'])}부터 {day(found['sunday'])}까지</p>
<h2>출석</h2>{table(attended)}
<h2>최근 {len(recent)}주 출석</h2>{table(recent)}
<h2>새 친구</h2>{table([("이번 주 등록", f"{joined['joined']}명"), ("환영 과정 진행", f"{joined['in_course']}명")])}
<h2>돌봄</h2>{table([
        (f"{cared['weeks']}주 이상 연속 결석", f"{cared['absent']}명 (연락 전 {cared['waiting']}명)"),
        ("출석을 입력하지 않아 알 수 없음", f"{cared['unclear']}명"), ("이번 주 생일", f"{cared['birthdays']}명"), ("이번 주 연락", f"{cared['contacts']}건")])}
</body></html>"""
