"""연간 일정표의 등록과 취소. 화면과 명령이 같은 길을 쓴다.

python -m app.plan plans/2027.json          준비한 일정을 캘린더에 등록. 여러 번 실행해도 중복되지 않고, 사람이 지운 일정은 되살리지 않는다.
python -m app.plan plans/2027.json --again  앱에서 '전체 등록 취소'를 누른 뒤 다시 등록
"""

import json
import sys
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from psycopg.types.json import Jsonb
from pydantic import Field, ValidationError

from app import schedule
from app.config import settings_from_env
from app.db import Conn, Row, log_access, migrate, open_pool
from app.forms import Form, Refused
from app.plan_table import Kind, Plan, Table, same

How = Literal["table", "excel", "scan", "file"]


def register(conn: Conn, table: Table, how: How, teacher_id: int | None) -> int:
    """표의 일정을 모두 등록하고 등록 번호를 돌려준다. 이미 있는 일정은 건너뛰고, 사람이 고치거나 지운 일정은 그대로 둔다."""
    conn.execute("select pg_advisory_xact_lock(%s)", (schedule.LOCK,))
    conn.execute("delete from plans where undone")
    made = conn.execute(
        "insert into plan_imports (year, title, how, notes, teacher_id) values (%s, %s, %s, '{}', %s) returning id",
        (table.year, table.title, how, teacher_id),
    ).fetchone()
    assert made is not None
    known = conn.execute("select p.*, e.name, e.held_on from plans p left join events e on e.id = p.event_id").fetchall()
    events = conn.execute("select e.* from events e where not exists (select from plans p where p.event_id = e.id)").fetchall()
    before = [row for row in known if row["removed_at"] is None]
    came, now = {_key(row["original"]): row for row in known if row["original"]}, {_key(schedule.shape(row)): row for row in before}
    added: list[Plan] = []
    matched: set[int] = set()
    left_out: list[dict[str, Any]] = [{"text": text, "why": why, "plan_id": None} for text, why in table.left_out]
    already = 0
    for plan in table.plans:
        key = (same(plan.title), plan.starts_on.isoformat(), plan.ends_on.isoformat(), plan.dated)
        row = now.get(key) or came.get(key)
        if row is None:
            event = next((each for each in events if plan.dated and _is(each, plan)), None)
            if event:
                events.remove(event)
            _insert(conn, plan, made["id"], event["id"] if event else None)
            added.append(plan)
            continue
        already += 1
        matched.add(row["id"])
        if row["removed_at"] is not None:
            left_out.append({"text": plan.title, "why": f"{_when(plan)}의 일정으로, 전에 삭제했습니다.", "plan_id": row["id"]})
        elif _key(schedule.shape(row)) != key and row["event_id"] is None:
            left_out.append({"text": plan.title, "why": "앱에서 고친 일정이 있어 그대로 두었습니다.", "plan_id": None})
    _tell_moved(conn, made["id"], added, [row for row in before if row["id"] not in matched])
    notes = {"added": len(added), "already": already, "left_out": left_out, "monthly": table.monthly, "warning": table.warning}
    conn.execute("update plan_imports set notes = %s where id = %s", (Jsonb(notes), made["id"]))
    return int(made["id"])


def _key(shape: dict[str, Any]) -> tuple[str, str, str, bool]:
    return same(shape["title"]), shape["starts_on"], shape["ends_on"], shape["dated"]


def _is(event: Row, plan: Plan) -> bool:
    return same(event["name"]) == same(plan.title) and plan.starts_on <= event["held_on"] <= plan.ends_on


def _when(plan: Plan) -> str:
    return f"{plan.starts_on.month}월 {plan.starts_on.day}일" if plan.dated else f"{plan.starts_on.month}월 중"


def _insert(conn: Conn, plan: Plan, import_id: int, event_id: int | None) -> None:
    row = {**vars(plan), "event_id": event_id}
    conn.execute(
        """insert into plans (title, kind, starts_on, ends_on, dated, tentative, note, checks, event_id, import_id, original)
           values (%(title)s, %(kind)s, %(starts_on)s, %(ends_on)s, %(dated)s, %(tentative)s, %(note)s, %(checks)s, %(event_id)s, %(import_id)s, %(original)s)""",
        {**row, "import_id": import_id, "original": Jsonb(schedule.shape(row))},
    )


def _tell_moved(conn: Conn, import_id: int, added: list[Plan], others: list[Row]) -> None:
    """이 표에는 없는 날에 제목이 같은 일정이 앱에 있으면, 날짜가 바뀐 것일 수 있다고 알린다."""
    for row in others:
        near = [plan for plan in added if same(plan.title) == same(row["title"]) and plan.starts_on.year == row["starts_on"].year]
        if not near:
            continue
        plan = min(near, key=lambda each: abs((each.starts_on - row["starts_on"]).days))
        when = f"{row['starts_on'].month}월 {row['starts_on'].day}일" if row["dated"] else f"{row['starts_on'].month}월 중"
        conn.execute(
            "update plans set checks = checks || %s::text where import_id = %s and title = %s and starts_on = %s",
            (f"앱에 이름이 같은 {when} 일정이 있습니다. 날짜가 바뀌었으면 이전 일정을 삭제해 주세요.", import_id, plan.title, plan.starts_on),
        )


def imports(conn: Conn) -> list[Row]:
    return conn.execute(
        """select i.id, i.year, i.title, i.how, i.created_at, i.undone_at, t.name as teacher,
                  (i.notes->>'added')::int as added
           from plan_imports i left join teachers t on t.id = i.teacher_id order by i.id desc limit 20"""
    ).fetchall()


def result(conn: Conn, import_id: int) -> Row:
    """등록 결과. 그 뒤에 고치거나 지운 일정은 지금의 모습으로 나온다."""
    found = _import(conn, import_id)
    rows = conn.execute(
        """select c.* from calendar_items c join plans p on p.id = c.id where p.import_id = %s order by c.starts_on, c.ends_on desc, c.kind <> 'season', c.id""",
        (import_id,),
    ).fetchall()
    return {**{name: found[name] for name in ("id", "year", "title", "how", "undone_at")}, **found["notes"], "plans": rows}


def undo(conn: Conn, import_id: int) -> dict[str, Any]:
    """등록 전으로 되돌린다. 그 뒤 사람이 고치거나 행사 준비를 시작한 일정은 남기고 제목을 알려 준다."""
    conn.execute("select pg_advisory_xact_lock(%s)", (schedule.LOCK,))
    if _import(conn, import_id)["undone_at"] is not None:
        raise Refused("이미 취소한 등록입니다.")
    rows = conn.execute(
        "select * from plans where import_id = %s and removed_at is null and not undone order by starts_on, id for update", (import_id,)
    ).fetchall()
    kept = [row for row in rows if schedule.shape(row) != row["original"]]
    gone = [row["id"] for row in rows if row not in kept]
    conn.execute("update plans set undone = true where id = any(%s)", (gone,))
    conn.execute("update plan_imports set undone_at = now() where id = %s", (import_id,))
    return {"undone": len(gone), "kept": [row["title"] for row in kept]}


def redo(conn: Conn, import_id: int) -> None:
    """방금 한 '전체 등록 취소'를 되돌린다."""
    conn.execute("select pg_advisory_xact_lock(%s)", (schedule.LOCK,))
    _import(conn, import_id)
    if conn.execute("update plans set undone = false where import_id = %s and undone", (import_id,)).rowcount == 0:
        raise Refused("되돌릴 일정이 없습니다. 일정표를 다시 등록해 주세요.")
    conn.execute("update plan_imports set undone_at = null where id = %s", (import_id,))


def _import(conn: Conn, import_id: int) -> Row:
    row = conn.execute("select * from plan_imports where id = %s", (import_id,)).fetchone()
    if row is None:
        raise Refused("등록한 일정표를 찾을 수 없습니다.")
    return row


# 준비한 파일


class _Item(Form):
    title: Annotated[str, Field(min_length=1, max_length=60)]
    kind: Kind
    starts_on: date
    ends_on: date
    tentative: bool = False
    note: str = ""


class _Undated(Form):
    month: Annotated[str, Field(pattern=r"^\d{4}-\d{2}$")]
    title: Annotated[str, Field(min_length=1, max_length=60)]
    kind: Kind
    tentative: bool = True


class _File(Form):
    year: int
    title: str
    items: list[_Item]
    undated: list[_Undated] = []
    every_month: list[str] = []


def from_file(content: Any) -> Table:
    found = _File.model_validate(content)
    plans = [Plan(each.title, each.kind, each.starts_on, each.ends_on, tentative=each.tentative, note=each.note) for each in found.items]
    for each in found.undated:
        first = date.fromisoformat(f"{each.month}-01")
        plans.append(Plan(each.title, each.kind, first, first, dated=False, tentative=each.tentative))
    dated = {same(plan.title) for plan in plans}
    return Table(found.year, found.title, sorted(plans, key=lambda plan: plan.starts_on), monthly=[each for each in found.every_month if same(each) not in dated])


def main() -> None:
    match sys.argv[1:]:
        case [path] | [path, "--again"]:
            again = len(sys.argv) == 3
        case _:
            raise SystemExit(__doc__)
    try:
        table = from_file(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError, ValidationError) as error:
        raise SystemExit(f"일정 파일을 읽을 수 없습니다: {error}") from None
    with open_pool(settings_from_env().database_url) as pool, pool.connection() as conn:
        migrate(conn)
        cancelled = conn.execute(
            """select 1 from plan_imports where how = 'file' and year = %s and undone_at is not null
                 and not exists (select from plan_imports i where i.how = 'file' and i.year = plan_imports.year and i.undone_at is null)""",
            (table.year,),
        ).fetchone()
        if cancelled and not again:
            print(f"앱에서 {table.year}년 일정의 등록을 취소한 기록이 있어 등록하지 않았습니다. 다시 등록하려면 끝에 --again을 붙여 주세요.")
            return
        with conn.transaction() as whole:
            done = result(conn, register(conn, table, "file", None))
            if done["added"] == 0:
                whole.force_rollback = True
        if done["added"]:
            log_access(conn, None, "일정표 등록", str(done["id"]))
            print(f"{table.title}: 일정 {done['added']}건을 등록했습니다. 이미 있는 일정 {done['already']}건은 그대로 두었습니다.")
        else:
            print(f"{table.title}: 새로 등록한 일정이 없습니다. {done['already']}건이 이미 있습니다.")


if __name__ == "__main__":
    main()
