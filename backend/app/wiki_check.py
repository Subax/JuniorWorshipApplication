"""월 1회 위키 점검. 규칙으로 찾을 수 있는 것은 규칙으로, 서로 다른 내용만 AI로 찾아 '확인할 일'에 등록한다."""

from collections import defaultdict
from datetime import date, timedelta
from typing import Annotated, Any

from psycopg.types.json import Jsonb
from pydantic import Field

from app import ai, todos, wiki_facts
from app.db import Conn, Row
from app.forms import Form, Refused
from app.intake import receiver
from app.wiki_ask import page_text
from app.wiki_draft import Line

STALE_DAYS = 365
"""가격, 연락 방법, 재료처럼 바뀌는 내용이 있는 페이지를 다시 확인하는 기간."""
AI_LETTERS = 60_000


class Conflict(Form):
    pages: Annotated[list[int], Field(min_length=2, max_length=2)]
    reason: Line


class Conflicts(Form):
    items: Annotated[list[Conflict], Field(max_length=20)]


def run(desk: ai.Desk, today: date) -> None:
    """매시간 불러도 된다. 이번 달의 점검을 한 번만 하고, AI가 실패하면 다음 날 다시 시도한다."""
    conn, month = desk.conn, today.replace(day=1)
    row = conn.execute("select * from wiki_checks where month = %s", (month,)).fetchone()
    if row and (row["ai_state"] == "done" or row["tried_on"] == today):
        return
    pages = conn.execute("select * from wiki_current order by saved_at desc, id desc").fetchall()
    findings = _by_rule(conn, pages, today)
    waits = desk.settings.provider != "off" and len(pages) > 1
    # AI를 부르기 전에 저장해 두면, 다른 프로그램이 동시에 점검하거나 중간에 멈춰도 하루에 두 번 보내지 않는다.
    _save(conn, month, findings, waits, today)
    conn.commit()
    if waits:
        try:
            findings += _by_ai(desk, pages)
        except Refused:
            return
        _save(conn, month, findings, False, today)


def _by_rule(conn: Conn, pages: list[Row], today: date) -> list[dict[str, Any]]:
    found = []
    pointed = {link for page in pages for link in page["links"]}
    ids = {page["id"] for page in pages}
    titles: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for page in pages:
        titles[page["kind"], "".join(page["title"].split()).lower()].append(page)
        if page["id"] not in pointed and not ids & set(page["links"]):
            found.append(_finding("alone", [page], "다른 페이지와 연결되지 않았습니다"))
        if page["kind"] in ("place", "supply") and page["saved_at"].date() < today - timedelta(days=STALE_DAYS):
            found.append(_finding("old", [page], "저장한 지 1년이 넘었습니다. 지금도 맞는지 확인해 주세요"))
        if page["event_id"] and page["facts"] != wiki_facts.facts(wiki_facts.event_record(conn, page["event_id"])):
            found.append(_finding("changed", [page], "저장한 뒤 앱 기록의 날짜, 인원, 비용이 바뀌었습니다"))
    found += [_finding("double", same, "이름이 같은 페이지가 있습니다") for same in titles.values() if len(same) > 1]
    return found


def _by_ai(desk: ai.Desk, pages: list[Row]) -> list[dict[str, Any]]:
    given, left = [], AI_LETTERS
    for page in pages:
        left -= len(page_text(page))
        if left < 0:
            break
        given.append(page)
    items = ai.ask(desk, "wiki_check", [ai.Material("위키 페이지", page_text(page)) for page in given], Conflicts).value.items
    return [
        _finding("conflict", [given[n - 1] for n in item.pages], item.reason)
        for item in items
        if len(set(item.pages)) == 2 and all(1 <= n <= len(given) for n in item.pages)
    ]


def _finding(kind: str, pages: list[Row], reason: str) -> dict[str, Any]:
    return {"kind": kind, "pages": [{"id": page["id"], "title": page["title"]} for page in pages], "reason": reason, "by_ai": kind == "conflict"}


def _save(conn: Conn, month: date, findings: list[dict[str, Any]], waits: bool, today: date) -> None:
    conn.execute(
        """insert into wiki_checks (month, findings, ai_state, tried_on) values (%s, %s, %s, %s)
           on conflict (month) do update set findings = excluded.findings, ai_state = excluded.ai_state, tried_on = excluded.tried_on""",
        (month, Jsonb(findings), "waiting" if waits else "done", today),
    )
    if findings:
        title = f"위키 점검: 확인할 곳 {len(findings)}군데"
        todos.add(conn, f"wiki:check:{month:%Y-%m}", "문서", title, "#/wiki/check", receiver(conn))


def latest(conn: Conn) -> Row | None:
    """가장 최근 점검. 그 뒤에 고친 페이지도 다음 점검까지 남는다."""
    return conn.execute("select month, findings, tried_on from wiki_checks order by month desc limit 1").fetchone()
