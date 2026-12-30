"""달란트 장부. 기록은 지우지 않고, 잔액은 항상 장부에서 계산한다."""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from app.db import Conn, Row
from app.deps import Refused


class Everyone(BaseModel):
    kind: Literal["everyone"]


class Grade(BaseModel):
    kind: Literal["grade"]
    grade: int


class OneStudent(BaseModel):
    kind: Literal["student"]
    student_id: int


Target = Everyone | Grade | OneStudent


@dataclass(frozen=True)
class Receipt:
    batch_id: int
    students: int


def grant(
    conn: Conn, target: Target, amount: int, reason: str, teacher_id: int, year: int, grades: range
) -> Receipt:
    match target:
        case Everyone():
            label, first_years = "전체", [year - grade + 1 for grade in grades]
            students = conn.execute("select id from students where first_grade_year = any(%s) and archived_on is null", (first_years,)).fetchall()
        case Grade(grade=grade):
            label = f"{grade}학년"
            students = conn.execute(
                "select id from students where first_grade_year = %s and archived_on is null", (year - grade + 1,)
            ).fetchall()
        case OneStudent(student_id=student_id):
            students = conn.execute("select id, name from students where id = %s and archived_on is null", (student_id,)).fetchall()
            label = students[0]["name"] if students else ""
    if not students:
        raise Refused("달란트를 받을 학생이 없습니다.")
    batch_id = _open_batch(conn, label, reason, teacher_id)
    conn.execute(
        "insert into talent_entries (batch_id, student_id, amount) select %s, unnest(%s::bigint[]), %s",
        (batch_id, [s["id"] for s in students], amount),
    )
    return Receipt(batch_id, len(students))


def spend(conn: Conn, student_id: int, amount: int, teacher_id: int) -> Receipt:
    student = _lock(conn, [student_id])
    if not student:
        raise Refused("학생을 찾을 수 없습니다.")
    balance = _balances(conn, [student_id])[student_id]
    if amount > balance:
        raise Refused(f"달란트가 부족합니다. 남은 달란트는 {balance}개입니다.")
    batch_id = _open_batch(conn, student[0]["name"], "달란트 시장", teacher_id)
    conn.execute(
        "insert into talent_entries (batch_id, student_id, amount, claimed_at) values (%s, %s, %s, now())",
        (batch_id, student_id, -amount),
    )
    return Receipt(batch_id, 1)


def cancel(conn: Conn, batch_id: int) -> None:
    rows = conn.execute("select student_id from talent_entries where batch_id = %s", (batch_id,)).fetchall()
    students = [row["student_id"] for row in rows]
    _lock(conn, students)
    conn.execute(
        "update talent_batches set cancelled_at = now() where id = %s and cancelled_at is null", (batch_id,)
    )
    if any(balance < 0 for balance in _balances(conn, students).values()):
        raise Refused("이미 사용한 달란트가 있어 취소할 수 없습니다.")


def claim(conn: Conn, student_id: int) -> None:
    _lock(conn, [student_id])
    conn.execute(
        """update talent_entries e set claimed_at = now() from talent_batches b
           where b.id = e.batch_id and b.cancelled_at is null and e.claimed_at is null and e.student_id = %s""",
        (student_id,),
    )


def waiting(conn: Conn, student_id: int) -> dict[str, Any]:
    gifts = conn.execute(
        """select e.id, e.amount, b.reason from talent_entries e join talent_batches b on b.id = e.batch_id
           where e.student_id = %s and e.claimed_at is null and b.cancelled_at is null order by e.id""",
        (student_id,),
    ).fetchall()
    return {"balance": _balances(conn, [student_id]).get(student_id, 0), "gifts": gifts}


def wallets(conn: Conn, year: int, grades: range) -> list[Row]:
    return conn.execute(
        """select s.id, s.name, %(year)s - s.first_grade_year + 1 as grade, w.balance, w.waiting
           from students s join talent_wallets w on w.student_id = s.id
           where s.first_grade_year = any(%(first)s) and s.archived_on is null order by grade, s.name, s.id""",
        {"year": year, "first": [year - grade + 1 for grade in grades]},
    ).fetchall()


def recent(conn: Conn) -> list[Row]:
    return conn.execute(
        """select b.id, b.target, b.reason, b.created_at, b.cancelled_at is not null as cancelled, t.name as teacher,
                  min(e.amount) as amount, count(*)::int as students
           from talent_batches b join talent_entries e on e.batch_id = b.id join teachers t on t.id = b.created_by
           group by b.id, t.name order by b.id desc limit 20"""
    ).fetchall()


def _open_batch(conn: Conn, target: str, reason: str, teacher_id: int) -> int:
    row = conn.execute(
        "insert into talent_batches (target, reason, created_by) values (%s, %s, %s) returning id",
        (target, reason, teacher_id),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def _lock(conn: Conn, student_ids: list[int]) -> list[Row]:
    """잔액을 바꾸는 작업은 학생 행을 먼저 잠가 동시에 두 번 차감되지 않게 한다."""
    return conn.execute(
        "select id, name from students where id = any(%s) order by id for update", (student_ids,)
    ).fetchall()


def _balances(conn: Conn, student_ids: list[int]) -> dict[int, int]:
    rows = conn.execute("select student_id, balance from talent_wallets where student_id = any(%s)", (student_ids,))
    return {row["student_id"]: row["balance"] for row in rows}
