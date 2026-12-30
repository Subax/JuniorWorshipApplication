"""토론의 진행: 질문 등록, 아이디어 작성, 의견 추가. 투표부터는 ideas.py가 맡는다.

- 열 때마다 settle()이 시간과 조건을 확인해 단계를 넘긴다. 따로 도는 프로그램은 없다.
- 2단계에서는 다른 사람의 카드 내용을 읽지 않는다. 이름은 5단계에서 처음 읽는다.
"""

from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from app import permissions
from app.auth import Teacher
from app.db import Conn, Row
from app.forms import Refused

Mode = Literal["meeting", "days"]
ASK, WRITE, REPLY, VOTE, PLAN = 1, 2, 3, 4, 5
STAGES = {ASK: "질문 등록", WRITE: "아이디어 작성", REPLY: "의견 추가", VOTE: "아이디어 투표", PLAN: "실행 계획"}
MINUTES = {ASK: 3, WRITE: 5, REPLY: 5, VOTE: 12, PLAN: 5}
"""30분 모임의 단계 시간. 3일 진행은 2, 3, 4단계가 하루씩이고 5단계는 셋째 날에 함께 끝난다."""
HAND = 2
"""한 사람이 한 번에 받는 카드 수."""


def add(conn: Conn, me: Teacher, question: str, limits: list[str], mode: Mode, decider_id: int | None, people: list[int]) -> int:
    row = conn.execute(
        "insert into discussions (question, limits, mode, host_id, decider_id) values (%s, %s, %s, %s, %s) returning id",
        (question, limits, mode, me.id, decider_id),
    ).fetchone()
    assert row is not None
    _invite(conn, row["id"], me.id, decider_id, people)
    return int(row["id"])


def change(conn: Conn, talk: Row, question: str, limits: list[str], mode: Mode, decider_id: int | None, people: list[int]) -> None:
    at_stage(talk, ASK)
    conn.execute(
        "update discussions set question = %s, limits = %s, mode = %s, decider_id = %s where id = %s",
        (question, limits, mode, decider_id, talk["id"]),
    )
    conn.execute("delete from discussion_people where discussion_id = %s", (talk["id"],))
    _invite(conn, talk["id"], talk["host_id"], decider_id, people)


def _invite(conn: Conn, talk_id: int, host_id: int, decider_id: int | None, people: list[int]) -> None:
    """고른 사람이 없으면 모든 선생님이 함께한다. '모두 완료'는 이 사람들을 기준으로 센다."""
    chosen = {host_id, *people, *([decider_id] if decider_id else [])}
    found = conn.execute(
        "select id from teachers where active and role <> 'tablet' and (%s or id = any(%s))", (not people, list(chosen))
    ).fetchall()
    if not chosen <= {row["id"] for row in found}:
        raise Refused("함께할 선생님을 다시 선택해 주세요.")
    for row in found:
        conn.execute("insert into discussion_people values (%s, %s)", (talk_id, row["id"]))


def open_talk(conn: Conn, talk_id: int, now: datetime) -> Row | None:
    """잠근 뒤 지금 단계로 맞춘 토론. 같은 토론의 요청은 차례대로 처리된다."""
    talk = conn.execute("select * from discussions where id = %s for update", (talk_id,)).fetchone()
    return settle(conn, talk, now) if talk else None


def settle(conn: Conn, talk: Row, now: datetime) -> Row:
    if talk["stage"] == WRITE and ready(conn, talk, now):
        talk = _enter(conn, talk, REPLY, now)
    elif talk["stage"] == REPLY and _all_replied(conn, talk) and (time_over(talk, now) or not _still_writing(conn, talk)):
        talk = _enter(conn, talk, VOTE, now)
    return talk


def ready(conn: Conn, talk: Row, now: datetime) -> bool:
    """다음 단계로 넘어갈 조건을 채웠는지."""
    if talk["stage"] == ASK:
        return talk["decider_id"] is not None
    if talk["stage"] == WRITE:
        n = progress(conn, talk)
        return n["cards"] > 0 and (time_over(talk, now) or n["done"] == n["people"])
    # 카드를 받은 사람이 자리를 비워도 시간이 끝나면 넘어갈 수 있다.
    return bool(talk["stage"] == REPLY and (_all_replied(conn, talk) or time_over(talk, now)))


def go_on(conn: Conn, talk: Row, now: datetime) -> None:
    if not ready(conn, talk, now):
        raise Refused(
            {
                ASK: "질문과 결정할 사람을 먼저 입력해 주세요.",
                WRITE: "카드가 한 장 이상 있고, 시간이 끝나거나 모두 완료하면 다음 단계로 넘어갑니다.",
                REPLY: "모든 카드에 의견이 달리거나 시간이 끝나면 다음 단계로 넘어갑니다.",
                VOTE: "결정할 사람이 아이디어를 고르고 이유를 입력하면 다음 단계로 넘어갑니다.",
                PLAN: "마지막 단계입니다.",
            }[talk["stage"]]
        )
    _enter(conn, talk, talk["stage"] + 1, now)


def extend(conn: Conn, talk: Row, now: datetime) -> None:
    """모임은 1분, 3일 진행은 하루를 더한다. 이미 끝난 시간은 지금부터 더한다."""
    if talk["due_at"] is None:
        raise Refused("아직 시작하지 않은 토론입니다.")
    more = timedelta(minutes=1) if talk["mode"] == "meeting" else timedelta(days=1)
    conn.execute("update discussions set due_at = %s where id = %s", (max(talk["due_at"], now) + more, talk["id"]))


def decide(conn: Conn, talk: Row, idea: UUID, reason: str, now: datetime) -> None:
    conn.execute("update discussions set chosen = %s, reason = %s where id = %s", (idea, reason, talk["id"]))
    _enter(conn, talk, PLAN, now)


def _enter(conn: Conn, talk: Row, stage: int, now: datetime) -> Row:
    if talk["mode"] == "meeting":
        due = now + timedelta(minutes=MINUTES[stage])
    else:
        due = talk["due_at"] if stage == PLAN else now + timedelta(days=1)
    row = conn.execute(
        "update discussions set stage = %s, due_at = %s where id = %s returning *", (stage, due, talk["id"])
    ).fetchone()
    assert row is not None
    return row


def time_over(talk: Row, now: datetime) -> bool:
    return talk["due_at"] is not None and bool(now >= talk["due_at"])


def progress(conn: Conn, talk: Row) -> Row:
    """사람 수와 카드 수. 누구인지는 돌려주지 않는다."""
    row = conn.execute(
        """select (select count(*)::int from discussion_people where discussion_id = %(id)s) as people,
                  (select count(done_at)::int from discussion_people where discussion_id = %(id)s) as done,
                  (select count(*)::int from cards where discussion_id = %(id)s) as cards""",
        {"id": talk["id"]},
    ).fetchone()
    assert row is not None
    return row


def _all_replied(conn: Conn, talk: Row) -> bool:
    return (
        conn.execute(
            """select 1 from cards c where discussion_id = %s
               and not exists (select 1 from card_deliveries d where d.card_id = c.id and d.reply is not null)""",
            (talk["id"],),
        ).fetchone()
        is None
    )


def _still_writing(conn: Conn, talk: Row) -> bool:
    """의견을 쓰는 중이거나 아직 한 장도 받지 않은 사람이 있는지."""
    return (
        conn.execute(
            """select 1 from card_deliveries d join cards c on c.id = d.card_id where c.discussion_id = %(talk)s and d.reply is null
               union all
               select 1 from discussion_people p where p.discussion_id = %(talk)s
                 and exists (select 1 from cards c where c.discussion_id = p.discussion_id and c.teacher_id <> p.teacher_id)
                 and not exists (select 1 from card_deliveries d join cards c on c.id = d.card_id
                                 where c.discussion_id = p.discussion_id and d.teacher_id = p.teacher_id)""",
            {"talk": talk["id"]},
        ).fetchone()
        is not None
    )


def at_stage(talk: Row, stage: int) -> None:
    if talk["stage"] != stage:
        raise Refused(f"'{STAGES[stage]}' 단계에서만 할 수 있습니다. 화면을 새로 열어 주세요.")


def leads(talk: Row, me: Teacher) -> bool:
    return me.id in (talk["host_id"], talk["decider_id"]) or permissions.is_admin(me)


def lead_only(talk: Row, me: Teacher) -> None:
    if not leads(talk, me):
        raise Refused("토론을 연 사람이나 결정할 사람만 할 수 있습니다.")


def join(conn: Conn, talk: Row, me: Teacher) -> None:
    """초대받지 않은 선생님도 참여하면 함께하는 사람이 된다."""
    conn.execute("insert into discussion_people values (%s, %s) on conflict do nothing", (talk["id"], me.id))


def write(conn: Conn, talk: Row, me: Teacher, text: str) -> UUID:
    at_stage(talk, WRITE)
    join(conn, talk, me)
    row = conn.execute(
        "insert into cards (discussion_id, teacher_id, text) values (%s, %s, %s) returning id", (talk["id"], me.id, text)
    ).fetchone()
    assert row is not None
    return UUID(str(row["id"]))


def rewrite(conn: Conn, talk: Row, me: Teacher, card_id: UUID, text: str | None) -> None:
    """text가 None이면 지운다. 다른 사람의 카드는 있는지도 알려 주지 않는다."""
    at_stage(talk, WRITE)
    mine = (card_id, talk["id"], me.id)
    if text is None:
        changed = conn.execute("delete from cards where id = %s and discussion_id = %s and teacher_id = %s", mine)
    else:
        changed = conn.execute("update cards set text = %s where id = %s and discussion_id = %s and teacher_id = %s", (text, *mine))
    if changed.rowcount == 0:
        raise Refused("내 카드만 고칠 수 있습니다.")


def finish_writing(conn: Conn, talk: Row, me: Teacher, done: bool, now: datetime) -> None:
    at_stage(talk, WRITE)
    join(conn, talk, me)
    conn.execute(
        "update discussion_people set done_at = %s where discussion_id = %s and teacher_id = %s",
        (now if done else None, talk["id"], me.id),
    )


def draw(conn: Conn, talk: Row, me: Teacher) -> None:
    """적게 배달된 다른 사람의 카드부터 두 장. 두 장을 마친 사람에게는 아직 의견이 없는 카드만 더 준다."""
    at_stage(talk, REPLY)
    join(conn, talk, me)
    held = conn.execute(
        """select count(*)::int as n, (count(*) filter (where d.reply is null))::int as waiting
           from card_deliveries d join cards c on c.id = d.card_id where c.discussion_id = %s and d.teacher_id = %s""",
        (talk["id"], me.id),
    ).fetchone()
    assert held is not None
    conn.execute(
        """insert into card_deliveries (card_id, teacher_id)
           select c.id, %(me)s from cards c
           where c.discussion_id = %(talk)s and c.teacher_id <> %(me)s
             and not exists (select 1 from card_deliveries d where d.card_id = c.id and d.teacher_id = %(me)s)
             and (%(first)s or not exists (select 1 from card_deliveries d where d.card_id = c.id and d.reply is not null))
           order by (select count(*) from card_deliveries d where d.card_id = c.id), c.id
           limit %(room)s""",
        {"me": me.id, "talk": talk["id"], "first": held["n"] < HAND, "room": HAND - held["waiting"]},
    )


def reply(conn: Conn, talk: Row, me: Teacher, card_id: UUID, text: str) -> None:
    at_stage(talk, REPLY)
    changed = conn.execute(
        """update card_deliveries d set reply = %s from cards c
           where c.id = d.card_id and c.id = %s and c.discussion_id = %s and d.teacher_id = %s""",
        (text, card_id, talk["id"], me.id),
    )
    if changed.rowcount == 0:
        raise Refused("받은 카드에만 의견을 쓸 수 있습니다.")


def cards(conn: Conn, talk: Row, me: Teacher) -> list[Row]:
    """지금 단계에서 볼 수 있는 카드만 읽는다. 순서는 무작위 번호를 따른다."""
    stage, seen = talk["stage"], "c.teacher_id = %(me)s"
    if stage == REPLY:
        seen = "(c.teacher_id = %(me)s or exists (select 1 from card_deliveries m where m.card_id = c.id and m.teacher_id = %(me)s))"
    elif stage > REPLY:
        seen = "true"
    names = {"talk": talk["id"], "me": me.id, "named": stage == PLAN}
    rows = conn.execute(
        f"""select c.id, c.text, c.idea, c.teacher_id = %(me)s as mine, case when %(named)s then t.name end as by
            from cards c join teachers t on t.id = c.teacher_id where c.discussion_id = %(talk)s and {seen} order by c.id""",
        names,
    ).fetchall()
    replies = conn.execute(
        """select d.card_id, d.reply as text, d.teacher_id = %(me)s as mine, case when %(named)s then t.name end as by
           from card_deliveries d join cards c on c.id = d.card_id join teachers t on t.id = d.teacher_id
           where c.discussion_id = %(talk)s and d.reply is not null order by md5(d.card_id::text || d.teacher_id)""",
        names,
    ).fetchall()
    for row in rows:
        row["replies"] = [{key: each[key] for key in ("text", "mine", "by")} for each in replies if each["card_id"] == row["id"]]
    return rows
