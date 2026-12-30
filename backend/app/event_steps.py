"""행사마다 고르는 준비 단계와, 선생님이 직접 추가한 단계.

- 기본 단계는 끈 것만 events.off_steps에 적는다. 끈 단계의 자료는 지우지 않고 숨기며, 다시 켜면 그대로 나온다.
- 신청한 아이가 있어야 하는 단계(NEEDS_SIGNUP)는 신청과 함께 꺼진다.
- 직접 추가한 단계는 기본 단계의 줄(LINES) 사이에 놓는다. 기본 단계의 순서는 바꾸지 않는다.
"""

from collections.abc import Collection
from datetime import date
from typing import Annotated, Literal, get_args

from pydantic import StringConstraints

from app import event_notices, orders, signups
from app.db import Conn, Row
from app.deps import today
from app.forms import BadValue, Form, Refused

Step = Literal["signup", "notices", "meals", "rooms", "check", "costs", "review"]
STEPS: tuple[Step, ...] = get_args(Step)
NEEDS_SIGNUP: tuple[Step, ...] = ("notices", "meals", "rooms", "check")
Line = Literal["form", "signup", "notices", "meals", "rooms", "check", "costs", "review"]
"""준비 순서의 줄. '신청' 단계 하나가 신청 양식과 신청 받기의 두 줄로 나온다."""
LINES: tuple[Line, ...] = get_args(Line)


class StepsForm(Form):
    on: list[Step]


class OwnStepForm(Form):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    owner_id: int | None = None
    due_on: date | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    done: bool = False
    after: Line | int | None = None
    """바로 앞의 줄이나 직접 추가한 단계의 번호. None은 맨 앞. 수정할 때 보내지 않으면 자리를 그대로 둔다."""


# 기본 단계


def off(on: Collection[Step]) -> list[Step]:
    """켤 단계를 받아 끌 단계를 돌려준다."""
    if "signup" not in on and any(step in on for step in NEEDS_SIGNUP):
        raise BadValue("공지, 식사 인원, 방과 조, 인원 확인은 신청을 받는 행사에서만 사용할 수 있습니다.")
    return [step for step in STEPS if step not in on]


def need(conn: Conn, event_id: int, step: Step) -> None:
    """끈 단계의 주소를 막는다."""
    row = conn.execute("select off_steps from events where id = %s", (event_id,)).fetchone()
    if row is not None and step in row["off_steps"]:
        raise Refused("이 행사에서 사용하지 않는 단계입니다. 행사 담당 선생님이 행사 개요의 '단계 선택'에서 켤 수 있습니다.")


def locked(conn: Conn, event: Row) -> dict[Step, str]:
    """지금 끄면 신청한 가정이나 아이를 놓칠 수 있는 단계와 그 이유."""
    found: dict[Step, str] = {}
    day = today()
    applied = conn.execute(
        "select count(*)::int as n from order_status where offer_id = %s and state <> 'cancelled'", (event["offer_id"],)
    ).fetchone()
    assert applied is not None
    if event["state"] == "open":
        found["signup"] = "신청을 받는 중입니다. 신청을 마감한 뒤에 끌 수 있습니다."
        if signups.meals(conn, event["id"]):
            found["meals"] = "보호자가 식사를 고르는 중입니다. 신청을 마감한 뒤에 끌 수 있습니다."
    elif applied["n"] and event["ends_on"] >= day:
        found["signup"] = f"신청한 아이가 {applied['n']}명 있습니다. 행사가 끝난 뒤에 끌 수 있습니다."
    if event["starts_on"] <= day <= event["ends_on"] and conn.execute(
        "select 1 from event_marks m join orders o using (number) where o.offer_id = %s limit 1", (event["offer_id"],)
    ).fetchone():
        found["check"] = "지금 인원을 확인하는 중입니다. 행사가 끝난 뒤에 끌 수 있습니다."
    return found


def choose(conn: Conn, event_id: int, on: Collection[Step]) -> None:
    orders.hold(conn)  # 신청을 시작하거나 안내를 만드는 일과 겹치지 않게 한다.
    event = signups.event(conn, event_id)
    wanted, reasons = off(on), locked(conn, event)
    for step in wanted:
        if step in reasons and step not in event["off_steps"]:
            raise Refused(reasons[step])
    conn.execute("update events set off_steps = %s where id = %s", (wanted, event_id))
    if "notices" in wanted and event["offer_id"] is not None:
        event_notices.withdraw(conn, event["offer_id"])
    if "review" in wanted:
        conn.execute("delete from todos where starts_with(key, %s)", (f"event-review:{event_id}:",))


# 직접 추가한 단계


def own(conn: Conn, event_ids: list[int]) -> list[Row]:
    """행사마다 놓인 순서대로."""
    return conn.execute(
        """select s.id, s.event_id, s.name, s.owner_id, t.name as owner, s.due_on, s.note, s.done, s.after
           from event_steps s left join teachers t on t.id = s.owner_id where s.event_id = any(%s)
           order by array_position(%s::text[], s.after) nulls first, s.position, s.id""",
        (event_ids, list(LINES)),
    ).fetchall()


def add(conn: Conn, event_id: int, form: OwnStepForm) -> int:
    _hold(conn, event_id)
    _check_owner(conn, form)
    after, position = _place(conn, event_id, form.after)
    row = conn.execute(
        """insert into event_steps (event_id, name, owner_id, due_on, note, done, after, position)
           values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
        (event_id, form.name, form.owner_id, form.due_on, form.note, form.done, after, position),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def change(conn: Conn, event_id: int, step_id: int, form: OwnStepForm) -> None:
    _hold(conn, event_id)
    _found(conn, event_id, step_id)
    _check_owner(conn, form)
    conn.execute(
        "update event_steps set name = %s, owner_id = %s, due_on = %s, note = %s, done = %s where id = %s",
        (form.name, form.owner_id, form.due_on, form.note, form.done, step_id),
    )
    if "after" in form.model_fields_set:
        if form.after == step_id:
            raise Refused("순서를 다시 선택해 주세요.")
        after, position = _place(conn, event_id, form.after)
        conn.execute("update event_steps set after = %s, position = %s where id = %s", (after, position, step_id))


def remove(conn: Conn, event_id: int, step_id: int) -> None:
    _found(conn, event_id, step_id)
    conn.execute("delete from event_steps where id = %s", (step_id,))


def _hold(conn: Conn, event_id: int) -> None:
    if conn.execute("select 1 from events where id = %s for update", (event_id,)).fetchone() is None:
        raise Refused("행사를 찾을 수 없습니다. 목록을 새로 열어 주세요.")


def _found(conn: Conn, event_id: int, step_id: int) -> Row:
    row = conn.execute("select after, position from event_steps where id = %s and event_id = %s", (step_id, event_id)).fetchone()
    if row is None:
        raise Refused("그 사이 삭제한 단계입니다. 화면을 새로 열어 주세요.")
    return row


def _check_owner(conn: Conn, form: OwnStepForm) -> None:
    if form.owner_id is not None and not conn.execute(
        "select 1 from teachers where id = %s and role <> 'tablet'", (form.owner_id,)
    ).fetchone():
        raise Refused("선생님을 찾을 수 없습니다.")


def _place(conn: Conn, event_id: int, after: Line | int | None) -> tuple[str | None, int]:
    """놓을 자리를 비우고 돌려준다. 뒤에 있던 단계는 하나씩 밀린다."""
    if isinstance(after, int):
        before = _found(conn, event_id, after)
        line, position = before["after"], before["position"] + 1
    else:
        line, position = after, 0
    conn.execute(
        """update event_steps set position = position + 1
           where event_id = %s and after is not distinct from %s and position >= %s""",
        (event_id, line, position),
    )
    return line, position
