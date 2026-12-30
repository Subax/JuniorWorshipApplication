"""관리자가 직접 만든 알림. 정한 때가 되면 작업 처리기가 받을 선생님의 알림 창(inbox.py)으로 보낸다.

- 앱의 알림 창으로는 언제나 전달한다.
- 카톡 알림톡은 지금 문구로 승인받은 번호가 있을 때만, 동의한 선생님에게 함께 보낸다(alerts.py).
- 문구는 개인정보 구역 밖에 저장되고 카카오로 나갈 수 있으므로 학생 정보를 쓰지 않는다.
"""

import calendar
import re
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from app import alerts
from app.auth import Duty
from app.db import Conn, Row
from app.forms import BadValue, Form, Refused
from app.sources import KST

VARIABLES = ("이름",)
"""문구에 넣을 수 있는 자리. 받는 선생님의 이름으로 바뀐다."""


class KindForm(Form):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    audience: Literal["everyone", "roles", "people"]
    roles: list[Literal["admin"] | Duty] = []
    teacher_ids: Annotated[list[int], Field(max_length=300)] = []
    repeats: Literal["now", "once", "weekly", "monthly"]
    send_on: date | None = None
    weekday: Annotated[int, Field(ge=1, le=7)] | None = None
    month_day: Annotated[int, Field(ge=1, le=31)] | None = None
    send_at: time | None = None

    @model_validator(mode="after")
    def complete(self) -> Self:
        for variable in re.findall(r"#\{([^}]*)\}", self.body):
            if variable not in VARIABLES:
                raise ValueError(f"#{{{variable}}}은(는) 사용할 수 없습니다. 사용 가능: #{{{'}, #{'.join(VARIABLES)}}}")
        self.roles = sorted(set(self.roles)) if self.audience == "roles" else []
        self.teacher_ids = sorted(set(self.teacher_ids)) if self.audience == "people" else []
        if self.audience != "everyone" and not (self.roles or self.teacher_ids):
            raise ValueError("받는 사람을 한 명 이상 선택해 주세요.")
        # 고르지 않은 방법의 값은 남기지 않는다.
        if self.repeats != "once":
            self.send_on = None
        if self.repeats != "weekly":
            self.weekday = None
        if self.repeats != "monthly":
            self.month_day = None
        if self.repeats == "now":
            self.send_at = None
        elif self.send_at is None or not (self.send_on or self.weekday or self.month_day):
            raise ValueError("보내는 날짜와 시각을 선택해 주세요.")
        return self


WHEN = ("repeats", "send_on", "weekday", "month_day", "send_at")


def next_time(kind: Mapping[str, Any], after: datetime) -> datetime | None:
    """after보다 뒤에 보낼 첫 때. 더 없으면 None."""
    if kind["repeats"] == "now":
        return None
    day = after.astimezone(KST).date()
    if kind["repeats"] == "once":
        days = [kind["send_on"]]
    elif kind["repeats"] == "weekly":
        first = day + timedelta(days=(kind["weekday"] - day.isoweekday()) % 7)
        days = [first, first + timedelta(days=7)]
    else:
        following = day.replace(day=1) + timedelta(days=31)
        # 그 날짜가 없는 달은 마지막 날에 보낸다.
        days = [
            month.replace(day=min(kind["month_day"], calendar.monthrange(month.year, month.month)[1])) for month in (day, following)
        ]
    times = (datetime.combine(each, kind["send_at"], KST) for each in days)
    return next((at for at in times if at > after), None)


def listed(conn: Conn) -> list[Row]:
    rows = conn.execute(
        """select k.id, k.name, k.body, k.audience, k.roles, k.teacher_ids, k.repeats, k.send_on, k.weekday, k.month_day,
                  to_char(k.send_at, 'HH24:MI') as send_at, k.active, k.next_at, k.template_id,
                  case when k.template_id is null then '미등록' when k.approved_body = k.body then '승인' else '승인 대기' end as state,
                  s.sent_at as last_at, cardinality(s.receivers) as last_count
           from alert_kinds k left join lateral (
             select sent_at, receivers from alert_sends where kind_id = k.id order by sent_at desc limit 1) s on true
           where not k.removed order by k.active desc, k.id"""
    ).fetchall()
    return rows


def teachers(conn: Conn) -> list[Row]:
    """받는 사람으로 고를 수 있는 선생님과 역할."""
    return conn.execute(
        """select t.id, t.name, array(select r.role from teacher_roles r where r.teacher_id = t.id)
                  || case when t.role = 'admin' then array['admin'] else '{}' end as roles
           from teachers t where t.active and t.role <> 'tablet' order by t.name, t.id"""
    ).fetchall()


def add(conn: Conn, form: KindForm, now: datetime) -> int:
    _check(conn, form, now)
    values = form.model_dump()
    row = conn.execute(
        """insert into alert_kinds (name, body, audience, roles, teacher_ids, repeats, send_on, weekday, month_day, send_at, next_at)
           values (%(name)s, %(body)s, %(audience)s, %(roles)s, %(teacher_ids)s, %(repeats)s, %(send_on)s, %(weekday)s, %(month_day)s,
                   %(send_at)s, %(next_at)s) returning id""",
        {**values, "next_at": _first(values, now)},
    ).fetchone()
    assert row is not None
    return int(row["id"])


def change(conn: Conn, kind_id: int, form: KindForm, now: datetime) -> None:
    """보내는 때를 바꾸지 않았으면 다음에 보낼 때도 그대로 둔다. 문구만 고쳤는데 다시 보내거나 건너뛰지 않게 한다."""
    before, values = _held(conn, kind_id), form.model_dump()
    moved = any(before[name] != values[name] for name in WHEN)
    if moved:
        _check(conn, form, now)
    next_at = before["next_at"] if not moved else _first(values, now) if before["active"] else None
    conn.execute(
        """update alert_kinds set name = %(name)s, body = %(body)s, audience = %(audience)s, roles = %(roles)s, teacher_ids = %(teacher_ids)s,
             repeats = %(repeats)s, send_on = %(send_on)s, weekday = %(weekday)s, month_day = %(month_day)s, send_at = %(send_at)s,
             next_at = %(next_at)s where id = %(id)s""",
        {**values, "next_at": next_at, "id": kind_id},
    )


def switch(conn: Conn, kind_id: int, on: bool, now: datetime) -> None:
    """사용 중지와 다시 사용. 멈춘 동안 지난 때는 보내지 않는다."""
    kind = _held(conn, kind_id)
    if kind["active"] != on:
        conn.execute("update alert_kinds set active = %s, next_at = %s where id = %s", (on, next_time(kind, now) if on else None, kind_id))


def remove(conn: Conn, kind_id: int) -> None:
    _held(conn, kind_id)
    conn.execute("update alert_kinds set removed = true, next_at = null where id = %s", (kind_id,))


def restore(conn: Conn, kind_id: int, now: datetime) -> None:
    """삭제의 실행 취소."""
    kind = _held(conn, kind_id, removed=True)
    next_at = next_time(kind, now) if kind["active"] else None
    conn.execute("update alert_kinds set removed = false, next_at = %s where id = %s", (next_at, kind_id))


def send_now(conn: Conn, kind_id: int, now: datetime) -> None:
    if not _held(conn, kind_id)["active"]:
        raise Refused("사용을 중지한 알림입니다. 먼저 다시 사용해 주세요.")
    conn.execute("update alert_kinds set next_at = %s where id = %s", (_minute(now), kind_id))


def approve(conn: Conn, kind_id: int, template_id: str) -> None:
    """카카오의 승인을 받은 번호. 지금 문구에만 쓴다. 비우면 카톡으로는 보내지 않는다."""
    _held(conn, kind_id)
    conn.execute(
        "update alert_kinds set template_id = %(number)s, approved_body = case when %(number)s::text is null then null else body end where id = %(id)s",
        {"number": template_id or None, "id": kind_id},
    )


def templates(conn: Conn) -> dict[str, str]:
    """지금 문구로 승인받은 알림의 템플릿 번호."""
    rows = conn.execute("select id, template_id from alert_kinds where approved_body = body")
    return {_template(row["id"]): row["template_id"] for row in rows}


def send_due(conn: Conn, now: datetime) -> None:
    """보낼 때가 된 알림을 보낸다. 서버가 오래 멈췄으면 놓친 것 가운데 마지막 하나만 보낸다."""
    rows = conn.execute("select * from alert_kinds where next_at <= %s for update skip locked", (now,)).fetchall()
    for kind in rows:
        due = kind["next_at"]
        while (later := next_time(kind, due)) is not None and later <= now:
            due = later
        _send(conn, kind, due)
        conn.execute("update alert_kinds set next_at = %s where id = %s", (next_time(kind, now), kind["id"]))


def _send(conn: Conn, kind: Row, due: datetime) -> None:
    people = _receivers(conn, kind)
    if not people:
        return
    sent = conn.execute(
        """insert into alert_sends (kind_id, title, body, receivers, sent_at) values (%s, %s, %s, %s, %s)
           on conflict (kind_id, sent_at) do nothing returning id""",
        (kind["id"], kind["name"], kind["body"], [person["id"] for person in people], due),
    ).fetchone()
    if sent is not None and kind["approved_body"] == kind["body"]:
        for person in people:
            alerts.schedule(conn, f"sent:{sent['id']}:{person['id']}", person["id"], _template(kind["id"]), {"이름": person["name"]}, due)


def _receivers(conn: Conn, kind: Mapping[str, Any]) -> list[Row]:
    return conn.execute(
        """select t.id, t.name from teachers t
           where t.active and t.role <> 'tablet' and case %(audience)s::text
             when 'everyone' then true
             when 'people' then t.id = any(%(teacher_ids)s::bigint[])
             else (t.role = 'admin' and 'admin' = any(%(roles)s::text[]))
               or exists (select from teacher_roles r where r.teacher_id = t.id and r.role = any(%(roles)s::text[])) end
           order by t.id""",
        {name: kind[name] for name in ("audience", "teacher_ids", "roles")},
    ).fetchall()


def _check(conn: Conn, form: KindForm, now: datetime) -> None:
    kind = form.model_dump()
    if form.repeats == "once" and next_time(kind, now) is None:
        raise BadValue("이미 지난 때입니다. 앞으로의 날짜와 시각을 선택해 주세요.")
    if form.repeats == "now" and not _receivers(conn, kind):
        raise BadValue("지금 받을 수 있는 선생님이 없습니다. 받는 사람을 다시 선택해 주세요.")


def _first(kind: Mapping[str, Any], now: datetime) -> datetime | None:
    return _minute(now) if kind["repeats"] == "now" else next_time(kind, now)


def _minute(now: datetime) -> datetime:
    """버튼을 거듭 눌러도 같은 분에는 한 번만 보낸다."""
    return now.replace(second=0, microsecond=0)


def _held(conn: Conn, kind_id: int, removed: bool = False) -> Row:
    row = conn.execute("select * from alert_kinds where id = %s and removed = %s for update", (kind_id, removed)).fetchone()
    if row is None:
        raise Refused("알림을 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    return row


def _template(kind_id: int) -> str:
    return f"kind:{kind_id}"
