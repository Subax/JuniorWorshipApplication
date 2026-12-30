"""선생님 계정의 수정, 역할, 사역 기간, 사용 중지."""

from datetime import date, time

import psycopg

from app import logins, manitto
from app.auth import Duty, Role
from app.db import Conn, Row, log_access
from app.deps import today
from app.forms import Refused


def listed(conn: Conn, stopped: bool) -> list[Row]:
    return conn.execute(
        """select t.id, t.login_id, t.name, t.role, t.google_email, t.serves, t.active,
                  t.phone, t.serves_from, t.serves_until,
                  array(select r.role from teacher_roles r where r.teacher_id = t.id order by r.role) as roles,
                  array(select c.name from class_teachers h join classes c on c.id = h.class_id
                        where h.teacher_id = t.id order by c.name) as classes
           from teachers t where t.role <> 'tablet' and (t.active or %s) order by t.active desc, t.name, t.id""",
        (stopped,),
    ).fetchall()


def powers(conn: Conn, teacher_id: int) -> tuple[bool, set[str]]:
    """관리자 여부와 역할. 없는 선생님이면 비어 있다."""
    row = conn.execute(
        "select role = 'admin' as admin, array(select role from teacher_roles where teacher_id = id) as roles from teachers where id = %s", (teacher_id,)
    ).fetchone()
    return (row["admin"], set(row["roles"])) if row else (False, set())


def change(conn: Conn, teacher_id: int, name: str, phone: str | None, serves_from: date | None, serves_until: date | None, worship: time, by: int) -> None:
    """선생님의 기본 정보. 종료일이 이미 지났으면 바로 사용을 중지한다."""
    before = _hold(conn, teacher_id)
    conn.execute(
        # 번호가 바뀌면 이전 번호로 받은 알림 동의는 끝난다.
        """update teachers set name = %s, alert_consent_on = case when phone = %s then alert_consent_on end, phone = %s,
             serves_from = %s, serves_until = %s where id = %s""",
        (name, phone, phone, serves_from, serves_until, teacher_id),
    )
    if serves_from != before["serves_from"]:
        manitto.move(conn, teacher_id, serves_from, worship)
    if before["active"] and serves_until is not None and serves_until < today():
        stop(conn, teacher_id, by)
    # 사역 기간을 벗어난 순서는 비워 두면 다른 선생님으로 다시 편성된다.
    conn.execute(
        """delete from duties d using teachers t where t.id = d.teacher_id and t.id = %s and d.held_on >= %s
             and (d.held_on < t.serves_from or d.held_on > t.serves_until)""",
        (teacher_id, today()),
    )


def empower(conn: Conn, teacher_id: int, admin: bool, roles: list[Duty], serves: bool, google_email: str | None) -> None:
    now = _hold(conn, teacher_id)
    role: Role = "admin" if admin else "teacher"
    if now["role"] == "admin" and not admin:
        _another_admin(conn, teacher_id)
    try:
        conn.execute(
            "update teachers set google_email = %s, role = %s, serves = %s where id = %s",
            (google_email.lower() if google_email else None, role, serves, teacher_id),
        )
    except psycopg.errors.UniqueViolation:
        raise Refused("이미 다른 선생님이 사용하는 구글 계정입니다.") from None
    set_roles(conn, teacher_id, roles)


def set_roles(conn: Conn, teacher_id: int, roles: list[Duty]) -> None:
    conn.execute("delete from teacher_roles where teacher_id = %s", (teacher_id,))
    conn.execute(
        "insert into teacher_roles select %s, unnest(%s::text[]) on conflict do nothing", (teacher_id, list(roles))
    )
    if "homeroom" not in roles:
        # 담임을 그만두면 그 반의 아이 문서를 바로 고칠 수 없게 된다.
        conn.execute("delete from class_teachers where teacher_id = %s", (teacher_id,))


def stop(conn: Conn, teacher_id: int, by: int | None) -> None:
    """기록에 남은 이름이 있으므로 지우지 않고 사용만 중지한다. 로그인은 바로 끊긴다. by가 None이면 종료일이 지나 자동으로 중지된 것이다."""
    if _hold(conn, teacher_id)["role"] == "admin":
        _another_admin(conn, teacher_id)
    conn.execute("update teachers set active = false where id = %s", (teacher_id,))
    logins.log_out_everywhere(conn, teacher_id)
    # 앞으로의 순서는 비워 두면 다른 선생님으로 다시 편성된다.
    conn.execute("delete from duties where teacher_id = %s and held_on >= %s", (teacher_id, today()))
    log_access(conn, by, "교사 사용 중지", str(teacher_id))


def resume(conn: Conn, teacher_id: int) -> None:
    _hold(conn, teacher_id)
    # 지난 종료일을 남겨 두면 다음 날 다시 중지된다.
    conn.execute(
        "update teachers set active = true, serves_until = case when serves_until >= %s then serves_until end where id = %s",
        (today(), teacher_id),
    )


def end_services(conn: Conn, day: date) -> None:
    """사역 종료일이 지난 선생님의 사용을 중지한다. 마지막 관리자는 아무도 들어올 수 없게 되므로 그대로 둔다."""
    for row in conn.execute("select id from teachers where active and role <> 'tablet' and serves_until < %s order by id", (day,)).fetchall():
        try:
            stop(conn, row["id"], None)
        except Refused:
            continue


def _hold(conn: Conn, teacher_id: int) -> Row:
    # 관리자 두 명이 동시에 서로를 해제해도 한 명은 남도록 차례로 처리한다.
    conn.execute("select pg_advisory_xact_lock(7316)")
    row = conn.execute("select role, active, serves_from from teachers where id = %s and role <> 'tablet'", (teacher_id,)).fetchone()
    if row is None:
        raise Refused("선생님을 찾을 수 없습니다.")
    return row


def _another_admin(conn: Conn, teacher_id: int) -> None:
    other = conn.execute(
        "select 1 from teachers where role = 'admin' and active and id <> %s limit 1", (teacher_id,)
    ).fetchone()
    if other is None:
        raise Refused("마지막 관리자입니다. 다른 선생님을 먼저 관리자로 지정해 주세요.")
