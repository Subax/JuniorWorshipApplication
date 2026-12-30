"""행사 후기. 행사 다음 날 함께한 선생님에게 질문 세 개를 확인할 일로 보낸다."""

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from pydantic import StringConstraints, model_validator

from app import todos
from app.auth import Teacher
from app.db import Conn
from app.forms import BadValue, Form, Refused
from app.privacy import NameCheck, refuse_names

QUESTIONS: dict[Literal["good", "bad", "next"], str] = {"good": "좋았던 점", "bad": "아쉬웠던 점", "next": "다음에 바꿀 점"}
ASK_DAYS = 14
"""이 기간이 지나면 확인할 일에서 내린다. 후기는 그 뒤에도 쓸 수 있다."""

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class ReviewForm(Form):
    good: Text = ""
    bad: Text = ""
    next: Text = ""

    @model_validator(mode="after")
    def not_empty(self) -> "ReviewForm":
        if not (self.good or self.bad or self.next):
            raise ValueError("한 가지 이상 적어 주세요.")
        return self


def _key(event_id: int, teacher_id: int) -> str:
    return f"event-review:{event_id}:{teacher_id}"


def ask(conn: Conn, today: date) -> None:
    """행사 다음 날부터 후기를 쓰지 않은 선생님의 확인할 일에 올린다."""
    for row in conn.execute(
        """select e.id, e.name, t.teacher_id,
                  %(today)s <= coalesce(e.ends_on, e.held_on) + %(days)s and not 'review' = any(e.off_steps)
                    and not exists (select from event_reviews r where r.event_id = e.id and r.teacher_id = t.teacher_id) as wanted
           from events e join event_teachers t on t.event_id = e.id
           where coalesce(e.ends_on, e.held_on) between %(today)s::date - %(days)s - 7 and %(today)s::date - 1""",
        {"today": today, "days": ASK_DAYS},
    ).fetchall():
        todos.keep(
            conn, row["wanted"], _key(row["id"], row["teacher_id"]), "행사", f"{row['name']}의 후기 세 가지를 남겨 주세요",
            f"#/events/{row['id']}/review", row["teacher_id"],
        )


def write(conn: Conn, event_id: int, form: ReviewForm, me: Teacher, today: date) -> str | None:
    """다시 내면 이전 답을 대신한다. 이름일 수 있는 낱말이 있으면 안내 문구를 돌려준다."""
    event = conn.execute("select coalesce(ends_on, held_on) as ends_on from events where id = %s", (event_id,)).fetchone()
    if event is None:
        raise Refused("행사를 찾을 수 없습니다.")
    if event["ends_on"] >= today:
        raise Refused("후기는 행사가 끝난 다음 날부터 작성할 수 있습니다.")
    answers = form.model_dump()
    if applicant_names(conn, event_id).find("\n".join(answers.values())).sure:
        raise BadValue("신청한 아이의 이름이 있어 저장하지 않았습니다. 이름을 지우고 다시 등록해 주세요.")
    warning = refuse_names(conn, *answers.values())
    conn.execute("delete from event_reviews where event_id = %s and teacher_id = %s", (event_id, me.id))
    for question, text in answers.items():
        if text:
            conn.execute(
                "insert into event_reviews (event_id, teacher_id, question, text) values (%s, %s, %s, %s)", (event_id, me.id, question, text)
            )
    todos.clear(conn, _key(event_id, me.id))
    return warning


def applicant_names(conn: Conn, event_id: int) -> NameCheck:
    """학생 명단에 없는 아이도 신청할 수 있어 신청자의 이름으로도 확인한다."""
    return NameCheck([
        row["child_name"]
        for row in conn.execute(
            """select distinct p.child_name from personal.order_people p join orders o using (number) join offers f on f.id = o.offer_id
               where f.event_id = %s order by 1""",
            (event_id,),
        )
    ])


def view(conn: Conn, event_id: int, me: Teacher) -> dict[str, Any]:
    """내 답과 모든 답. 다른 선생님의 답에는 쓴 사람을 표시하지 않는다."""
    rows = conn.execute("select id, question, text, teacher_id from event_reviews where event_id = %s order by question, id", (event_id,)).fetchall()
    return {
        "questions": QUESTIONS,
        "mine": {row["question"]: row["text"] for row in rows if row["teacher_id"] == me.id},
        "answers": [{"id": row["id"], "question": row["question"], "text": row["text"]} for row in rows],
        "written": len({row["teacher_id"] for row in rows}),
    }
