"""행사 캘린더의 일정. 제목과 날짜만 있는 한 줄이고, 행사 준비를 시작하면 행사(events) 한 건과 이어진다.

이어진 뒤에는 이름과 날짜를 행사에서만 바꾼다. 지운 일정은 표시만 해 두어 실행 취소할 수 있고, 같은 표를 다시 넣어도 되살아나지 않는다.
"""

from collections.abc import Collection
from datetime import date, timedelta
from typing import Annotated, Any, Self

from pydantic import Field, StringConstraints, model_validator

from app import event_steps, events
from app.db import Conn, Row
from app.folders import FORBIDDEN, MAX_NAME
from app.forms import Form, Refused
from app.plan_table import MAX_DAYS, MAX_TITLE, Kind, same
from app.sources import DocumentSource

LOCK = 7320
MARGIN = timedelta(days=7)
"""한 해의 첫 주와 마지막 주에 함께 보이는 앞뒤 해의 날."""
SHAPE = ("title", "kind", "starts_on", "ends_on", "dated", "tentative", "note", "event_id")
"""일정의 모습. 등록한 때의 모습(original)과 다르면 사람이 고친 일정이다."""


class PlanBody(Form):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE)]
    kind: Kind
    starts_on: date
    ends_on: date
    dated: bool = True
    """False이면 달만 정해진 일정."""
    tentative: bool = False
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    checks: Annotated[list[Annotated[str, StringConstraints(max_length=300)]], Field(max_length=10)] = []
    """비교해 볼 점. 저장하면 확인한 것으로 보고 비우며, 저장을 취소할 때만 이전 내용을 다시 보낸다."""

    @model_validator(mode="after")
    def check_days(self) -> Self:
        if not self.dated:
            self.starts_on = self.ends_on = self.starts_on.replace(day=1)
        if self.ends_on < self.starts_on:
            raise ValueError("끝나는 날은 시작하는 날보다 빠를 수 없습니다.")
        if (self.ends_on - self.starts_on).days > MAX_DAYS:
            raise ValueError("기간은 두 달까지 입력할 수 있습니다.")
        return self


def shape(row: Row) -> dict[str, Any]:
    return {name: row[name].isoformat() if isinstance(row[name], date) else row[name] for name in SHAPE}


def year(conn: Conn, chosen: int) -> list[Row]:
    return conn.execute(
        "select * from calendar_items where ends_on >= %s and starts_on <= %s order by starts_on, ends_on desc, kind <> 'season', id",
        (date(chosen, 1, 1) - MARGIN, date(chosen, 12, 31) + MARGIN),
    ).fetchall()


def add(conn: Conn, body: PlanBody) -> int:
    row = conn.execute(
        """insert into plans (title, kind, starts_on, ends_on, dated, tentative, note)
           values (%(title)s, %(kind)s, %(starts_on)s, %(ends_on)s, %(dated)s, %(tentative)s, %(note)s) returning id""",
        body.model_dump(),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def change(conn: Conn, plan_id: int, body: PlanBody) -> None:
    _free(conn, plan_id)
    conn.execute(
        """update plans set title = %(title)s, kind = %(kind)s, starts_on = %(starts_on)s, ends_on = %(ends_on)s, dated = %(dated)s,
             tentative = %(tentative)s, note = %(note)s, checks = %(checks)s where id = %(id)s""",
        body.model_dump() | {"id": plan_id},
    )


def remove(conn: Conn, plan_id: int) -> None:
    _free(conn, plan_id)
    conn.execute("update plans set removed_at = now() where id = %s", (plan_id,))


def restore(conn: Conn, plan_id: int) -> None:
    conn.execute("update plans set removed_at = null where id = %s", (_hold(conn, plan_id)["id"],))


def start(
    conn: Conn, source: DocumentSource | None, plan_id: int, steps: Collection[event_steps.Step] = event_steps.STEPS
) -> int:
    """행사 준비를 시작한다. 두 번 눌러도 행사는 하나다."""
    conn.execute("select pg_advisory_xact_lock(%s)", (events.LOCK,))
    plan = _hold(conn, plan_id)
    if plan["event_id"] is not None:
        return int(plan["event_id"])
    if plan["removed_at"] is not None:
        raise Refused("삭제한 일정입니다. 캘린더를 새로 열어 주세요.")
    if not plan["dated"]:
        raise Refused("날짜를 먼저 정해 주세요. 행사 준비는 날짜가 있는 일정에서 시작합니다.")
    name = " ".join(FORBIDDEN.sub(" ", plan["title"]).split())[:MAX_NAME].strip() or "행사"
    known = conn.execute(
        "select id from events e where name = %s and held_on = %s and not exists (select from plans p where p.event_id = e.id)",
        (name, plan["starts_on"]),
    ).fetchone()
    event_id = known["id"] if known else events.add(conn, source, name, plan["starts_on"], plan["ends_on"], steps)
    conn.execute("update plans set event_id = %s where id = %s", (event_id, plan_id))
    return int(event_id)


def link(conn: Conn, event_id: int, name: str, held_on: date) -> None:
    """행사 목록에서 등록한 행사와 이름, 날짜가 같은 일정을 잇는다. 달력에 두 번 나오지 않게 한다."""
    rows = conn.execute(
        """select id, title from plans where event_id is null and removed_at is null and not undone and dated and %s between starts_on and ends_on
           order by id for update""",
        (held_on,),
    ).fetchall()
    if found := next((row for row in rows if same(row["title"]) == same(name)), None):
        conn.execute("update plans set event_id = %s where id = %s", (event_id, found["id"]))


def _hold(conn: Conn, plan_id: int) -> Row:
    row = conn.execute("select * from plans where id = %s and not undone for update", (plan_id,)).fetchone()
    if row is None:
        raise Refused("일정을 찾을 수 없습니다. 캘린더를 새로 열어 주세요.")
    return row


def _free(conn: Conn, plan_id: int) -> None:
    row = _hold(conn, plan_id)
    if row["removed_at"] is not None:
        raise Refused("삭제한 일정입니다. 캘린더를 새로 열어 주세요.")
    if row["event_id"] is not None:
        raise Refused("행사 준비를 시작한 일정입니다. 이름과 날짜의 변경, 삭제는 행사 화면에서 진행해 주세요.")
