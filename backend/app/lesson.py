"""공과 나눔지. 확정된 설교 원고로 학년별 질문의 초안을 만들고, 사람이 고쳐 확정한 뒤 인쇄한다."""

from datetime import date
from typing import Annotated, Any

from psycopg.types.json import Jsonb
from pydantic import Field, StringConstraints

from app import ai, manuscript
from app.auth import Teacher
from app.config import Church
from app.db import Conn, Row
from app.forms import BadValue, Form, Refused
from app.privacy import refuse_names

MAX_TEXT = 20_000
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Grade(Form):
    grade: int
    questions: Annotated[list[Question], Field(max_length=8)]


class SheetQuestion(Form):
    text: Question
    draft: str | None = None
    """AI가 처음 쓴 문장. text와 같으면 AI 초안 그대로, 다르면 사람이 고친 것이다. 사람이 쓴 질문에는 없다."""


class SheetGrade(Form):
    grade: int
    questions: Annotated[list[SheetQuestion], Field(max_length=8)]


class Draft(Form):
    grades: Annotated[list[Grade], Field(max_length=12)]


def sermon(conn: Conn, held_on: date) -> dict[str, Any] | None:
    """사람이 확인 완료한 주일 원고. 확인 완료 뒤에 고쳤으면 다시 확인할 때까지 쓰지 않는다."""
    week = conn.execute(
        "select 1 from worship_weeks where held_on = %s and confirmed_revision = revision", (held_on,)
    ).fetchone()
    if week is None:
        return None
    paper = conn.execute(
        "select text from manuscripts where held_on = %s and kind = 'sermon' order by id desc", (held_on,)
    ).fetchall()
    slides = conn.execute("select body from caption_slides where held_on = %s and body <> '' order by place", (held_on,)).fetchall()
    if not slides:
        return None
    readings = [manuscript.read("sermon", row["text"]) for row in paper]
    read = next((each for each in readings if each.blocks), None)
    return {
        "title": (read.title if read else None) or "", "passage": (read.passage if read else None) or "",
        "text": "\n\n".join(manuscript.plain(row["body"]) for row in slides),
    }


def make(
    desk: ai.Desk, church: Church, held_on: date, title: str, passage: str, text: str, by_hand: bool, me: Teacher
) -> tuple[int, str | None]:
    conn = desk.conn
    warning = refuse_names(conn, title, passage, text)
    drafted: dict[int, list[str]] = {}
    if not by_hand:
        materials = [
            ai.Material("설교 원고", "\n".join([title, passage, text])),
            ai.Material("학년", ", ".join(str(grade) for grade in church.grades)),
        ]
        drafted = {each.grade: each.questions for each in ai.ask(desk, "lesson_questions", materials, Draft).value.grades}
    grades = [{"grade": grade, "questions": [{"text": each, "draft": each} for each in drafted.get(grade, [])]} for grade in church.grades]
    row = conn.execute(
        """insert into lesson_sheets (held_on, title, passage, text, grades, created_by) values (%s, %s, %s, %s, %s, %s)
           returning id""",
        (held_on, title, passage, text, Jsonb(grades), me.id),
    ).fetchone()
    assert row is not None
    return int(row["id"]), warning


def sheet(conn: Conn, sheet_id: int) -> Row | None:
    row = conn.execute(
        """select s.*, t.name as confirmed_name from lesson_sheets s left join teachers t on t.id = s.confirmed_by where s.id = %s""",
        (sheet_id,),
    ).fetchone()
    if row is None:
        return None
    done = row["confirmed_revision"] == row["revision"]
    return {key: row[key] for key in ("id", "held_on", "title", "passage", "text", "grades", "revision")} | {
        "confirmed": {"by": row["confirmed_name"], "at": row["confirmed_at"]} if done else None
    }


def change(conn: Conn, sheet_id: int, seen: int, title: str, passage: str, grades: list[SheetGrade], church: Church) -> str | None:
    """고치면 새 판이 되어 다시 확정해야 한다."""
    old = _hold(conn, sheet_id, seen)
    if sorted(each.grade for each in grades) != list(church.grades):
        raise BadValue("학년이 맞지 않습니다. 화면을 새로 열어 주세요.")
    warning = refuse_names(conn, title, passage, *(question.text for each in grades for question in each.questions))
    drafts = {question["draft"] for each in old["grades"] for question in each["questions"]}
    for question in (question for each in grades for question in each.questions):
        if question.draft not in drafts:
            question.draft = None
    conn.execute(
        "update lesson_sheets set title = %s, passage = %s, grades = %s, revision = revision + 1 where id = %s",
        (title, passage, Jsonb([each.model_dump() for each in sorted(grades, key=lambda each: each.grade)]), sheet_id),
    )
    return warning


def confirm(conn: Conn, sheet_id: int, seen: int, me: Teacher) -> None:
    row = _hold(conn, sheet_id, seen)
    empty = [str(each["grade"]) for each in row["grades"] if not each["questions"]]
    if empty:
        raise Refused(f"질문이 없는 학년이 있습니다: {', '.join(empty)}학년")
    conn.execute(
        "update lesson_sheets set confirmed_revision = revision, confirmed_by = %s, confirmed_at = now() where id = %s", (me.id, sheet_id)
    )


def _hold(conn: Conn, sheet_id: int, seen: int) -> Row:
    row = conn.execute("select * from lesson_sheets where id = %s for update", (sheet_id,)).fetchone()
    if row is None or row["revision"] != seen:
        raise Refused("그사이 내용이 바뀌었습니다. 화면을 새로 열어 주세요.")
    return row


def paper(found: Row, church: Church) -> dict[str, Any]:
    """인쇄할 내용. 한 학년이 한 장이고, 원고 전체는 넣지 않는다."""
    if found["confirmed"] is None:
        raise Refused("확정한 나눔지만 인쇄할 수 있습니다.")
    return {
        "church": church.name, "ministry": church.ministry, "held_on": found["held_on"], "title": found["title"], "passage": found["passage"],
        "pages": [{"heading": f"{each['grade']}학년 나눔지", "questions": [question["text"] for question in each["questions"]]} for each in found["grades"]],
    }
