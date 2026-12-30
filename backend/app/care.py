"""결석 돌봄. 연속 결석과 이번 주 생일을 담임에게 알리고 안부 문구를 준비한다. 문구는 자동으로 보내지 않는다.

미입력은 결석으로 세지 않는다. 한 명도 출석하지 않은 주일은 예배가 없던 날로 본다.
"""

from datetime import date, timedelta
from typing import Any, Literal

from app import children, permissions, todos
from app.auth import Teacher
from app.config import Church
from app.db import Conn, Row

Kind = Literal["absence", "birthday"]
SUNDAYS_BACK = 26


def held_sundays(conn: Conn, day: date) -> list[date]:
    """예배가 있던 주일. 최근 것이 먼저다."""
    rows = conn.execute(
        """select distinct held_on from attendance where extract(isodow from held_on) = 7 and held_on <= %s and held_on > %s
           order by held_on desc""",
        (day, day - timedelta(weeks=SUNDAYS_BACK)),
    )
    return [row["held_on"] for row in rows]


def look(conn: Conn, church: Church, day: date, me: Teacher | None = None, today: date | None = None) -> dict[str, list[Row]]:
    """연락할 아이. me가 있으면 그 선생님이 문서를 열 수 있는 아이만 읽는다. 지난 주를 볼 때는 today에 오늘을 넣는다.

    day보다 뒤에 한 연락은 읽지 않으므로, 끝난 주의 값은 나중의 연락으로 바뀌지 않는다.
    """
    everyone = me is None or permissions.opens_every_child(me)
    students = conn.execute(
        """select s.id, s.name, s.class_id, k.name as class_name, %(year)s - s.first_grade_year + 1 as grade, s.created_at::date as joined_on,
                  (select r.body -> 'basic' ->> 'birthday' from personal.child_revisions r
                   where r.student_id = s.id order by r.revision desc limit 1) as birthday,
                  (select max(c.contacted_on) from care_contacts c where c.student_id = s.id and c.kind = 'absence' and c.contacted_on <= %(day)s) as called_on,
                  (select max(c.contacted_on) from care_contacts c where c.student_id = s.id and c.kind = 'birthday' and c.contacted_on <= %(day)s) as greeted_on,
                  array(select a.held_on from attendance a where a.student_id = s.id) as came,
                  array(select x.held_on from absences x where x.student_id = s.id) as missed
           from students s left join classes k on k.id = s.class_id
           where s.archived_on is null and %(year)s - s.first_grade_year + 1 between %(low)s and %(high)s
             and (%(everyone)s or exists (select 1 from class_teachers h where h.class_id = s.class_id and h.teacher_id = %(me)s))
           order by k.name nulls last, s.name, s.id""",
        {"day": day, "year": day.year, "low": church.grades[0], "high": church.grades[-1], "everyone": everyone, "me": me.id if me else None},
    ).fetchall()
    sundays = held_sundays(conn, day)
    monday = day - timedelta(days=day.weekday())
    found: dict[str, list[Row]] = {"absences": [], "unclear": [], "birthdays": []}
    for student in students:
        child = {name: student[name] for name in ("id", "name", "grade", "class_id", "class_name")}
        states = _states(student, sundays, today or day)
        window = states[: church.absence_weeks]
        streak = next((number for number, (_, state) in enumerate(states) if state != "absent"), len(states))
        if streak >= church.absence_weeks:
            # 연락한 뒤에도 기준만큼 더 결석하면 다시 알린다.
            called = student["called_on"]
            since = [on for on, _ in states[:streak] if called is None or on > called]
            child |= {"weeks": streak, "since": states[streak - 1][0], "contacted_on": called if called and called >= states[streak - 1][0] else None}
            found["absences"].append(child | {"waiting": len(since) >= church.absence_weeks, "key": since[-1] if since else None})
        elif len(window) == church.absence_weeks and all(state != "present" for _, state in window):
            found["unclear"].append(child | {"missing": [on for on, state in window if state is None]})
        if student["birthday"] and (birthday := _this_week(date.fromisoformat(student["birthday"]), monday)):
            greeted = student["greeted_on"] if student["greeted_on"] and student["greeted_on"] >= monday else None
            found["birthdays"].append(child | {"birthday": birthday, "contacted_on": greeted, "waiting": greeted is None})
    return found


def _states(student: Row, sundays: list[date], today: date) -> list[tuple[date, str | None]]:
    states: list[tuple[date, str | None]] = []
    for on in sundays:
        state = "present" if on in student["came"] else "absent" if on in student["missed"] else None
        # 오늘은 아직 출석을 입력하는 중일 수 있고, 등록하기 전의 주일은 물을 것이 없다.
        if state is None and (on == today or on < student["joined_on"]):
            continue
        states.append((on, state))
    return states


def _this_week(birthday: date, monday: date) -> date | None:
    for on in (monday + timedelta(days=number) for number in range(7)):
        leap_day = (birthday.month, birthday.day) == (2, 29) and (on + timedelta(days=1)).month == 3 and on.month == 2
        if (on.month, on.day) == (birthday.month, birthday.day) or leap_day:
            return on
    return None


def messages(kind: Kind, name: str, weeks: int, church: Church) -> list[str]:
    """규칙으로 만든 안부 문구. 선생님이 고르고 고쳐서 직접 보낸다."""
    hello = f"안녕하세요, {church.name} {church.ministry}입니다."
    if kind == "birthday":
        return [
            f"{hello} 이번 주 {name} 어린이의 생일을 축하합니다. 건강하고 기쁜 한 해가 되기를 기도합니다.",
            f"{name} 어린이, 생일을 진심으로 축하해요! 주일에 만나서 함께 축하하고 싶어요.",
            f"{hello} {name} 어린이의 생일을 맞아 축하 인사를 전합니다. 함께 기도할 제목이 있으면 편하게 알려 주세요.",
        ]
    return [
        f"{hello} 최근 {weeks}주 동안 {name} 어린이를 만나지 못해 안부를 전합니다. 잘 지내고 있나요?",
        f"{name} 어린이, 잘 지내고 있나요? 선생님이 보고 싶어서 연락했어요. 다음 주일에 만나면 정말 반가울 거예요.",
        f"{hello} {name} 어린이와 가정의 평안을 위해 기도하고 있습니다. 도움이 필요한 일이 있으면 편하게 알려 주세요.",
    ]


def for_screen(conn: Conn, church: Church, day: date, me: Teacher) -> dict[str, Any]:
    found = look(conn, church, day, me)
    kinds: tuple[tuple[str, Kind], ...] = (("absences", "absence"), ("birthdays", "birthday"))
    for name, kind in kinds:
        for child in found[name]:
            basic = children.current(conn, child["id"])[1].basic
            child |= {
                "guardian": basic.guardian, "phone": basic.phone,
                "messages": messages(kind, child["name"], child.get("weeks", 0), church),
                "undo_id": _contact_today(conn, child["id"], kind, day, me),
            }
            child.pop("key", None)
    return {"weeks": church.absence_weeks, "sundays": held_sundays(conn, day)[: church.absence_weeks], **found}


def contact(conn: Conn, student_id: int, kind: Kind, note: str, day: date, me: Teacher) -> tuple[int, int]:
    """연락한 내용은 아이 문서의 '일상' 기록으로 남긴다. (연락 번호, 아이 문서의 판본)을 돌려준다."""
    label = "결석 안부 연락" if kind == "absence" else "생일 축하 연락"
    revision = children.add_record(
        conn, student_id, children.NewRecord(type="일상", date=day, text=f"{label}: {note}" if note else label), me
    )
    made = conn.execute(
        """insert into care_contacts (student_id, kind, contacted_on, teacher_id, record_id) values (%s, %s, %s, %s, %s)
           returning id""",
        (student_id, kind, day, me.id, f"R-{revision}"),
    ).fetchone()
    assert made is not None
    return int(made["id"]), revision


def _contact_today(conn: Conn, student_id: int, kind: Kind, day: date, me: Teacher) -> int | None:
    """take_back으로 취소할 수 있는 연락의 번호."""
    row = conn.execute(
        "select max(id) as id from care_contacts where student_id = %s and kind = %s and contacted_on = %s and teacher_id = %s",
        (student_id, kind, day, me.id),
    ).fetchone()
    return row["id"] if row else None


def take_back(conn: Conn, contact_id: int, day: date, me: Teacher) -> int | None:
    """오늘 내가 남긴 연락을 아이 문서의 기록과 함께 지운다. 그 아이의 번호를 돌려준다. 그런 연락이 없으면 None."""
    gone = conn.execute(
        "delete from care_contacts where id = %s and teacher_id = %s and contacted_on = %s returning student_id, record_id",
        (contact_id, me.id, day),
    ).fetchone()
    if gone is None:
        return None
    children.remove_record(conn, gone["student_id"], gone["record_id"], me)
    return int(gone["student_id"])


def remind(conn: Conn, church: Church, day: date) -> None:
    """담임의 할 일에 올린다. 담임이 없는 아이는 관리자에게 보낸다. 제목에는 반 이름과 인원만 쓴다."""
    found = look(conn, church, day)
    homerooms: dict[int, list[todos.Receiver | int]] = {}
    for row in conn.execute("select h.class_id, h.teacher_id from class_teachers h join teachers t on t.id = h.teacher_id where t.active"):
        homerooms.setdefault(row["class_id"], []).append(row["teacher_id"])
    wanted: dict[str, tuple[str, str, str, todos.Receiver | int]] = {}

    def put(child: Row, key: str, title: str) -> None:
        for to in homerooms.get(child["class_id"], ["admin"]):
            wanted[f"care:{key}:{to}"] = ("돌봄", f"{title} ({child['class_name'] or '반 없음'})", "#/care", to)

    for child in found["absences"]:
        if child["waiting"]:
            put(child, f"absence:{child['id']}:{child['key']}", f"{church.absence_weeks}주 이상 연속 결석, 안부 연락")
    for child in found["birthdays"]:
        if child["waiting"]:
            put(child, f"birthday:{child['id']}:{child['birthday']}", f"{child['birthday'].month}월 {child['birthday'].day}일 생일, 축하 연락")
    rooms: dict[int | None, list[Row]] = {}
    for child in found["unclear"]:
        rooms.setdefault(child["class_id"], []).append(child)
    for class_id, group in rooms.items():
        last = max(on for child in group for on in child["missing"])
        put(group[0], f"unclear:{class_id}:{last}", f"출석 미입력으로 결석 확인 불가 {len(group)}명, 출석 입력")
    todos.match(conn, "care:", wanted)
