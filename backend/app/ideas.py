"""토론의 뒷부분: 카드 묶기, 투표, 걱정 카드, 결정, 해 볼 일, 해 본 결과, 아이들의 선택, 아이디어 보관함."""

import re
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app import discussions, todos
from app.auth import Teacher
from app.db import Conn, Row
from app.discussions import PLAN, VOTE, at_stage
from app.forms import Refused

Result = Literal["keep", "fix", "stop"]
VOTES = 3
TOP = 3
"""걱정 카드를 쓰는 안의 수."""
COMMON = ("어떻게", "무엇", "어떤", "우리", "아이들", "아이", "선생님", "있을까", "할까", "하면", "하는", "좋을까", "함께", "위해", "정도")
"""질문마다 나와서 비슷한 정도를 알려 주지 못하는 낱말."""


def ideas(conn: Conn, talk: Row, me: Teacher) -> list[Row]:
    """안마다 카드, 표, 위치. 표는 투표가 끝난 뒤에만 보여 준다. 먼저 나온 표를 따라가지 않게 한다."""
    if talk["stage"] < VOTE:
        return []
    closed = talk["voting_closed_at"] is not None
    rows = conn.execute(
        """select c.idea as id, array_agg(distinct c.id) as cards, count(distinct v.teacher_id)::int as votes,
                  coalesce(bool_or(v.teacher_id = %s), false) as my_vote,
                  round(avg(c.good))::int as good, round(avg(c.easy))::int as easy
           from cards c left join card_votes v on v.card_id = c.id
           where c.discussion_id = %s group by c.idea order by c.idea""",
        (me.id, talk["id"]),
    ).fetchall()
    worries = conn.execute("select idea, text from worries where discussion_id = %s order by id", (talk["id"],)).fetchall()
    if closed:
        rows.sort(key=lambda row: -row["votes"])
    for place, row in enumerate(rows):
        row["top"] = closed and place < TOP and row["votes"] > 0
        row["worries"] = [each["text"] for each in worries if each["idea"] == row["id"]]
        if not closed:
            row["votes"] = None
    return rows


def voters(conn: Conn, talk: Row) -> int:
    """투표한 사람의 수. 누구인지와 어느 안인지는 알려 주지 않는다."""
    row = conn.execute(
        "select count(distinct v.teacher_id)::int as n from card_votes v join cards c on c.id = v.card_id where c.discussion_id = %s",
        (talk["id"],),
    ).fetchone()
    assert row is not None
    return int(row["n"])


def bundle(conn: Conn, talk: Row, cards: list[UUID]) -> UUID:
    """카드들을 안 하나로 묶는다. 한 장만 보내면 묶음에서 뺀다."""
    _voting(talk)
    idea = uuid4()
    changed = conn.execute(
        "update cards set idea = %s where discussion_id = %s and id = any(%s)", (idea, talk["id"], cards)
    )
    if changed.rowcount != len(set(cards)):
        raise Refused("카드를 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    return idea


def vote(conn: Conn, talk: Row, me: Teacher, chosen: list[UUID]) -> None:
    """고른 안 전체를 새로 저장한다. 한 안에는 한 표만 준다."""
    _voting(talk)
    discussions.join(conn, talk, me)
    conn.execute(
        "delete from card_votes v using cards c where c.id = v.card_id and c.discussion_id = %s and v.teacher_id = %s",
        (talk["id"], me.id),
    )
    added = conn.execute(
        """insert into card_votes select distinct on (idea) id, %s from cards
           where discussion_id = %s and idea = any(%s) order by idea, id""",
        (me.id, talk["id"], chosen),
    )
    if added.rowcount != len(set(chosen)):
        raise Refused("카드 묶음이 바뀌었습니다. 화면을 새로 열어 다시 골라 주세요.")


def place(conn: Conn, talk: Row, idea: UUID, good: int, easy: int) -> None:
    at_stage(talk, VOTE)
    changed = conn.execute(
        "update cards set good = %s, easy = %s where discussion_id = %s and idea = %s", (good, easy, talk["id"], idea)
    )
    if changed.rowcount == 0:
        raise Refused("아이디어를 찾을 수 없습니다. 화면을 새로 열어 주세요.")


def close_voting(conn: Conn, talk: Row, now: datetime) -> None:
    _voting(talk)
    conn.execute("update discussions set voting_closed_at = %s where id = %s", (now, talk["id"]))


def worry(conn: Conn, talk: Row, me: Teacher, idea: UUID, text: str) -> None:
    at_stage(talk, VOTE)
    if idea not in [row["id"] for row in ideas(conn, talk, me) if row["top"]]:
        raise Refused("투표를 마감한 뒤, 표를 많이 받은 세 안에만 걱정 카드를 쓸 수 있습니다.")
    conn.execute("insert into worries (discussion_id, idea, text) values (%s, %s, %s)", (talk["id"], idea, text))


def decide(conn: Conn, talk: Row, me: Teacher, idea: UUID, reason: str, now: datetime) -> None:
    at_stage(talk, VOTE)
    if me.id != talk["decider_id"]:
        raise Refused("결정할 사람만 아이디어를 선택할 수 있습니다.")
    if talk["voting_closed_at"] is None:
        raise Refused("투표를 먼저 마감해 주세요.")
    if idea not in [row["id"] for row in ideas(conn, talk, me)]:
        raise Refused("아이디어를 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    discussions.decide(conn, talk, idea, reason, now)


def decision(talk: Row, found: list[Row]) -> dict[str, Any] | None:
    if talk["chosen"] is None:
        return None
    votes = {row["id"]: row["votes"] for row in found}
    return {"idea": talk["chosen"], "reason": talk["reason"], "against_votes": votes[talk["chosen"]] < max(votes.values())}


def plan(conn: Conn, talk: Row, title: str, owner_id: int, due_on: date, look_for: str) -> None:
    """해 볼 일을 맡을 사람의 '확인할 일'에 등록한다. 해 본 결과를 등록하면 목록에서 사라진다."""
    at_stage(talk, PLAN)
    if conn.execute("select 1 from teachers where id = %s and active and role <> 'tablet'", (owner_id,)).fetchone() is None:
        raise Refused("맡을 선생님을 다시 선택해 주세요.")
    saved = conn.execute(
        """insert into trials (discussion_id, title, owner_id, due_on, look_for) values (%s, %s, %s, %s, %s)
           on conflict (discussion_id) do update set title = excluded.title, owner_id = excluded.owner_id,
             due_on = excluded.due_on, look_for = excluded.look_for where trials.result is null""",
        (talk["id"], title, owner_id, due_on, look_for),
    )
    if saved.rowcount == 0:
        raise Refused("해 본 결과를 등록한 계획은 고칠 수 없습니다.")
    todos.clear(conn, _todo(talk))
    todos.add(conn, _todo(talk), "토론", f"해 볼 일 ({due_on.month}월 {due_on.day}일까지): {title}", f"#/discussions/{talk['id']}", owner_id)


def look_back(conn: Conn, talk: Row, result: Result, note: str) -> None:
    changed = conn.execute(
        "update trials set result = %s, note = %s where discussion_id = %s", (result, note, talk["id"])
    )
    if changed.rowcount == 0:
        raise Refused("실행 계획을 먼저 등록해 주세요.")
    todos.clear(conn, _todo(talk))


def trial(conn: Conn, talk: Row) -> Row | None:
    return conn.execute(
        """select r.title, r.owner_id, t.name as owner, r.due_on, r.look_for, r.result, r.note
           from trials r join teachers t on t.id = r.owner_id where r.discussion_id = %s""",
        (talk["id"],),
    ).fetchone()


def open_poll(conn: Conn, talk: Row, options: list[dict[str, str]]) -> None:
    """태블릿에는 한 번에 하나만 띄운다. 다시 열면 수를 처음부터 센다."""
    if talk["stage"] < VOTE:
        raise Refused("'아이디어 투표' 단계부터 아이들에게 물어볼 수 있습니다.")
    conn.execute("select pg_advisory_xact_lock(7316)")
    conn.execute("update polls set open = false where open")
    conn.execute(
        """insert into polls (discussion_id, options) values (%s, %s) on conflict (discussion_id)
           do update set options = excluded.options, counts = excluded.counts, open = true""",
        (talk["id"], Jsonb(options)),
    )


def poll(conn: Conn, talk: Row) -> Row | None:
    return conn.execute("select options, counts, open from polls where discussion_id = %s", (talk["id"],)).fetchone()


def tablet_poll(conn: Conn) -> Row | None:
    """아이들에게는 지금까지의 수를 보여 주지 않는다."""
    return conn.execute("select discussion_id as id, options from polls where open").fetchone()


def pick(conn: Conn, discussion_id: int, choice: int) -> None:
    changed = conn.execute(
        "update polls set counts[%(at)s] = counts[%(at)s] + 1 where discussion_id = %(id)s and open", {"at": choice + 1, "id": discussion_id}
    )
    if changed.rowcount == 0:
        raise Refused("지금은 고르는 시간이 아니에요.")


def seeds(conn: Conn, like: str) -> list[Row]:
    """결정이 끝난 토론에서 뽑히지 않은 카드. like를 주면 같은 낱말이 많은 순서로 찾는다."""
    rows = conn.execute(
        """select c.id, c.text, d.id as discussion_id, d.question from cards c join discussions d on d.id = c.discussion_id
           where d.chosen is not null and c.idea <> d.chosen order by d.id desc, c.id""",
    ).fetchall()
    if not like:
        return rows[:100]
    wanted = _words(like)
    scored = [(sum(any(_same(a, b) for b in _words(f"{row['text']} {row['question']}")) for a in wanted), row) for row in rows]
    return [row for score, row in sorted(scored, key=lambda each: -each[0]) if score > 0][:10]


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[가-힣a-z0-9]{2,}", text.lower()) if not word.startswith(COMMON)}


def _same(a: str, b: str) -> bool:
    """'캠프에서'와 '캠프'처럼 조사가 붙은 낱말도 같게 본다."""
    return a.startswith(b) or b.startswith(a) or (min(len(a), len(b)) > 2 and a[:-1] == b[:-1])


def remove(conn: Conn, talk: Row) -> None:
    todos.clear(conn, _todo(talk))
    conn.execute("delete from discussions where id = %s", (talk["id"],))


def _voting(talk: Row) -> None:
    at_stage(talk, VOTE)
    if talk["voting_closed_at"] is not None:
        raise Refused("투표가 마감되었습니다.")


def _todo(talk: Row) -> str:
    return f"discussion:{talk['id']}"
