"""확인할 일. 어느 모듈이든 같은 목록에 등록하고, 받을 사람의 홈 화면에 나온다.

- key가 같은 일은 한 번만 생긴다. 끝낸 일을 다시 등록해도 다시 나오지 않는다.
- 조건이 있는 동안만 보이는 일(연결 끊김 등)은 keep()을 쓴다. 조건이 사라지면 목록에서도 사라진다.
- 제목은 개인정보 구역 밖에 저장되므로 학생 정보를 쓰지 않는다.
- 홈이 원래 기록에서 바로 세는 일(백업, 안부, 순서 교체, 사진 확인, 새 친구)은 등록하지 않는다.
"""

from collections.abc import Collection
from typing import Literal, get_args

from app import permissions, screens
from app.auth import Duty, Teacher
from app.db import Conn, Row

Receiver = Literal["admin"] | Duty


def add(conn: Conn, key: str, kind: str, title: str, href: str, to: Receiver | int) -> None:
    """to는 역할의 이름이나 선생님의 번호. 이미 있는 일이면 제목과 주소만 새로 고친다."""
    role, teacher_id = (None, to) if isinstance(to, int) else (to, None)
    conn.execute(
        """insert into todos (key, kind, title, href, role, teacher_id) values (%s, %s, %s, %s, %s, %s)
           on conflict (key) do update set title = excluded.title, href = excluded.href""",
        (key, kind, title, href, role, teacher_id),
    )


def clear(conn: Conn, key: str) -> None:
    """더 볼 필요가 없는 일. 같은 key로 다시 등록할 수 있다."""
    conn.execute("delete from todos where key = %s", (key,))


def keep(conn: Conn, wanted: bool, key: str, kind: str, title: str, href: str, to: Receiver | int) -> None:
    if wanted:
        add(conn, key, kind, title, href, to)
    else:
        clear(conn, key)


def match(conn: Conn, prefix: str, wanted: dict[str, tuple[str, str, str, Receiver | int]]) -> None:
    """prefix로 시작하는 일을 wanted(key마다 종류, 제목, 주소, 받을 사람)와 똑같이 맞춘다. 끝낸 일은 끝낸 채로 둔다."""
    conn.execute("delete from todos where starts_with(key, %s) and key <> all(%s)", (prefix, list(wanted)))
    for key in sorted(wanted):
        add(conn, key, *wanted[key])


MODULES = {
    "#/discussions": ("discussion",), "#/orders": ("orders", "events"), "#/captions": ("captions",), "#/events": ("events",),
    "#/wiki": ("wiki",), "#/lesson": ("lesson",), "#/care": ("care",), "#/cover": ("roster",), "#/sound": ("sound",),
}
"""할 일의 주소가 속한 모듈. 모듈을 모두 끄면 할 일도 숨긴다."""


def mine(conn: Conn, me: Teacher, modules: Collection[str]) -> list[Row]:
    hidden = screens.hidden(conn)
    closed = screens.closed_to(me, hidden)
    rows = conn.execute(
        """select id, kind, title, href, created_at, role from todos
           where done_at is null and (teacher_id = %s or role = any(%s)) order by created_at, id""",
        (me.id, _may_finish(me)),
    ).fetchall()
    return [
        {name: value for name, value in row.items() if name != "role"} for row in rows
        if ((needed := MODULES.get("/".join(row["href"].split("/")[:2]))) is None or any(module in modules for module in needed))
        and (at := screens.screen_at(row["href"])) not in closed
        # 받을 역할에게 숨긴 화면의 일은 아무도 못 보게 되므로 관리자가 받는다.
        and (row["role"] in (None, *_roles(me)) or at in hidden.get(row["role"], ()))
    ]


def finish(conn: Conn, todo_id: int, me: Teacher) -> bool:
    done = conn.execute(
        """update todos set done_at = coalesce(done_at, now()), done_by = coalesce(done_by, %s)
           where id = %s and (teacher_id = %s or role = any(%s))""",
        (me.id, todo_id, me.id, _may_finish(me)),
    )
    return done.rowcount == 1


def reopen(conn: Conn, todo_id: int, me: Teacher) -> bool:
    """끝냄의 실행 취소. 끝낸 본인만 한다."""
    opened = conn.execute("update todos set done_at = null, done_by = null where id = %s and done_by = %s", (todo_id, me.id))
    return opened.rowcount == 1


def _roles(me: Teacher) -> list[str]:
    return [*me.roles, *(["admin"] if permissions.is_admin(me) else [])]


def _may_finish(me: Teacher) -> list[str]:
    """관리자는 다른 역할의 일도 끝낼 수 있다."""
    return ["admin", *get_args(Duty)] if permissions.is_admin(me) else _roles(me)
