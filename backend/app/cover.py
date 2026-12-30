"""선생님 일정과 대타(roster 모듈). 못 오는 날을 등록하면 맡은 일의 대타를 가능한 선생님에게 요청한다.

기도와 광고는 duties의 교체 요청을 그대로 쓰고, 담임이 모두 못 오는 반만 class_covers에 둔다.
"""

from datetime import date, timedelta
from typing import Any

from app import duties, todos
from app.auth import Teacher
from app.db import Conn, Row
from app.forms import Refused

LATE_DAYS = 3
"""이만큼 남을 때까지 맡은 사람이 없으면 관리자에게 알린다."""


def add_away(conn: Conn, held_on: date, me: Teacher, today: date) -> None:
    conn.execute("insert into away_days (teacher_id, held_on) values (%s, %s) on conflict do nothing", (me.id, held_on))
    # 대타로 맡은 반이 있으면 다시 빈자리가 된다.
    conn.execute("update class_covers set taken_by = null, taken_at = null where held_on = %s and taken_by = %s", (held_on, me.id))
    sync(conn, today)


def remove_away(conn: Conn, held_on: date, me: Teacher, today: date) -> None:
    """이미 다른 선생님이 맡은 일은 그대로 둔다."""
    conn.execute("delete from away_days where teacher_id = %s and held_on = %s", (me.id, held_on))
    conn.execute("update duties set swap_wanted = false where teacher_id = %s and held_on = %s", (me.id, held_on))
    sync(conn, today)


def sync(conn: Conn, today: date) -> None:
    """못 오는 날, 순서, 담임이 바뀐 것을 요청과 할 일에 반영한다."""
    duties.fill(conn, today)  # 같은 잠금을 써서 요청이 차례로 처리된다.
    conn.execute(
        """update duties d set swap_wanted = true from away_days a
           where a.teacher_id = d.teacher_id and a.held_on = d.held_on and d.held_on >= %s and not d.swap_wanted""",
        (today,),
    )
    conn.execute(
        """update class_covers c set taken_by = null, taken_at = null from teachers t
           where t.id = c.taken_by and (not t.active or c.held_on > t.serves_until) and c.held_on >= %s""",
        (today,),
    )
    # 담임이 한 명이라도 오는 반에는 대타가 필요 없다.
    conn.execute(
        """with needed as (
             select a.held_on, h.class_id
             from away_days a join class_teachers h using (teacher_id) join teachers t on t.id = a.teacher_id and t.active
             where a.held_on >= %(today)s
               and exists (select 1 from students s where s.class_id = h.class_id and s.archived_on is null)
               and not exists (
                 select 1 from class_teachers o join teachers w on w.id = o.teacher_id and w.active
                 where o.class_id = h.class_id
                   and not exists (select 1 from away_days b where b.teacher_id = o.teacher_id and b.held_on = a.held_on))
           ), gone as (
             delete from class_covers c where c.held_on >= %(today)s and c.taken_by is null
               and not exists (select 1 from needed n where n.held_on = c.held_on and n.class_id = c.class_id)
           )
           insert into class_covers (held_on, class_id) select distinct held_on, class_id from needed on conflict do nothing""",
        {"today": today},
    )
    wanted: dict[str, tuple[str, str, str, todos.Receiver | int]] = {}
    for request in requests(conn, today):
        if request["taken_by"] is not None:
            continue
        what = f"{request['held_on'].month}월 {request['held_on'].day}일 {request['name']}"
        key = f"cover:{request['held_on']}:{request['kind']}:{request['class_id'] or ''}"
        free = available(conn, request)
        for teacher_id in free:
            wanted[f"{key}:{teacher_id}"] = ("순서", f"{what} 대타 요청", "#/cover", teacher_id)
        if not free or request["held_on"] <= today + timedelta(days=LATE_DAYS):
            wanted[f"{key}:admin"] = ("순서", f"{what} 대타를 찾지 못했습니다", "#/cover", "admin")
    todos.match(conn, "cover:", wanted)


def requests(conn: Conn, today: date) -> list[Row]:
    """대타 요청. 순서는 맡은 사람이 생기면 그 사람의 순서가 되므로 목록에서 빠진다."""
    return conn.execute(
        """select r.*, t.name as taken_name from (
             select d.held_on, d.kind, null::bigint as class_id, null::bigint as id,
                    case d.kind when 'prayer' then '기도' else '광고' end as name, null::bigint as taken_by
             from duties d where d.swap_wanted and d.held_on >= %(today)s
             union all
             select c.held_on, 'homeroom', c.class_id, c.id, k.name || ' 담임', c.taken_by
             from class_covers c join classes k on k.id = c.class_id where c.held_on >= %(today)s
           ) r left join teachers t on t.id = r.taken_by order by r.held_on, r.kind desc, r.name""",
        {"today": today},
    ).fetchall()


def available(conn: Conn, request: Row, homerooms: bool = False) -> list[int]:
    """그날 올 수 있고 다른 일을 맡지 않은 선생님. 기도와 광고는 순서 편성에 포함된 선생님만 맡는다.

    다른 반의 담임에게는 먼저 요청하지 않는다. homerooms가 참이면 두 반을 함께 맡을 수 있는 담임도 넣는다.
    """
    rows = conn.execute(
        """select t.id from teachers t
           where t.active and t.role <> 'tablet' and %(day)s between coalesce(t.serves_from, %(day)s) and coalesce(t.serves_until, %(day)s)
             and not exists (select 1 from away_days a where a.teacher_id = t.id and a.held_on = %(day)s)
             and case when %(class)s::bigint is null
                 then t.serves and not exists (select 1 from duties d where d.teacher_id = t.id and d.held_on = %(day)s)
                 else (%(homerooms)s or not exists (select 1 from class_teachers h where h.teacher_id = t.id))
                   and not exists (select 1 from class_covers c where c.taken_by = t.id and c.held_on = %(day)s) end
           order by t.id""",
        {"day": request["held_on"], "class": request["class_id"], "homerooms": homerooms},
    )
    return [row["id"] for row in rows]


def take_duty(conn: Conn, held_on: date, kind: duties.Kind, me: Teacher, today: date) -> None:
    duties.take(conn, held_on, kind, me)
    sync(conn, today)


def give_back_duty(conn: Conn, held_on: date, kind: duties.Kind, me: Teacher, today: date) -> None:
    duties.give_back(conn, held_on, kind, me)
    sync(conn, today)


def take_class(conn: Conn, cover_id: int, me: Teacher, today: date) -> None:
    """다른 반의 담임도 맡을 수 있다. 화면을 연 뒤에 달라진 것까지 여기에서 다시 확인한다."""
    duties.hold(conn)
    row = conn.execute("select held_on, class_id from class_covers where id = %s and held_on >= %s", (cover_id, today)).fetchone()
    if row is None:
        raise Refused("대타 요청이 취소되었습니다. 화면을 새로 열어 주세요.")
    duties.comes(conn, row["held_on"], me)
    busy = conn.execute("select 1 from class_covers where held_on = %s and taken_by = %s", (row["held_on"], me.id)).fetchone()
    if busy:
        raise Refused("같은 날 다른 반을 이미 맡았습니다.")
    if me.id not in available(conn, row, homerooms=True):
        raise Refused("이 계정으로는 그날의 대타를 맡을 수 없습니다. 관리자에게 확인해 주세요.")
    # 동시에 눌러도 먼저 저장한 한 사람만 맡는다.
    taken = conn.execute(
        "update class_covers set taken_by = %s, taken_at = now() where id = %s and taken_by is null", (me.id, cover_id)
    )
    if taken.rowcount == 0:
        raise Refused("이미 다른 선생님이 맡았습니다.")
    sync(conn, today)


def give_back_class(conn: Conn, cover_id: int, me: Teacher, today: date) -> None:
    """수락의 실행 취소. 다시 빈자리가 되어 다른 선생님에게 요청한다."""
    changed = conn.execute(
        "update class_covers set taken_by = null, taken_at = null where id = %s and taken_by = %s and held_on >= %s", (cover_id, me.id, today)
    )
    if changed.rowcount == 0:
        raise Refused("내가 맡은 대타만 취소할 수 있습니다.")
    sync(conn, today)


def for_screen(conn: Conn, me: Teacher, today: date) -> dict[str, Any]:
    found = requests(conn, today)
    for request in found:
        request["can_take"] = request["taken_by"] is None and me.id in available(conn, request, homerooms=True)
        request["mine"] = request.pop("taken_by") == me.id
    away = conn.execute(
        """select a.held_on, a.teacher_id, t.name from away_days a join teachers t on t.id = a.teacher_id
           where a.held_on >= %s and t.active order by a.held_on, t.name""",
        (today,),
    ).fetchall()
    classes = conn.execute(
        "select k.name from class_teachers h join classes k on k.id = h.class_id where h.teacher_id = %s order by k.name, k.id", (me.id,)
    )
    return {
        "my_classes": [row["name"] for row in classes],
        "mine": [row["held_on"] for row in away if row["teacher_id"] == me.id],
        "away": [{"held_on": row["held_on"], "teacher": row["name"]} for row in away],
        "requests": found,
    }
