"""위키에 묻기. 낱말로 관련 페이지를 고른 뒤 그 페이지만 AI에 보내고, 근거 페이지가 없는 답은 보여 주지 않는다."""

from datetime import date
from typing import Annotated, Any

from pydantic import Field

from app import ai, wiki, wiki_facts
from app.db import Row
from app.forms import Form
from app.wiki_draft import Line

PAGES = 5
NOT_FOUND = "찾지 못했습니다"


class Said(Form):
    text: Line
    sources: list[int]


class Reply(Form):
    sentences: Annotated[list[Said], Field(max_length=10)]


def ask(desk: ai.Desk, question: str, today: date) -> dict[str, Any]:
    pages = wiki.search(desk.conn, question, limit=PAGES)
    if not pages:
        return {"answer": NOT_FOUND, "sentences": [], "pages": [], "note": None}
    given = [ai.Material("위키 페이지", page_text(page)) for page in pages]
    asked = ai.Material("질문", f"{question}\n(오늘은 {today.isoformat()})")
    try:
        found = ai.ask(desk, "wiki_answer", [*given, asked], Reply).value.sentences
    except ai.AiUnavailable as reason:
        # AI가 없어도 찾은 페이지는 열어 볼 수 있다.
        return {"answer": None, "sentences": [], "pages": [_link(page) for page in pages], "note": str(reason)}
    kept = [each for each in found if _backed(each, pages)]
    if not kept:
        return {"answer": NOT_FOUND, "sentences": [], "pages": [], "note": None}
    used = [page for n, page in enumerate(pages, start=1) if any(n in each.sources for each in kept)]
    return {
        "answer": " ".join(each.text for each in kept),
        "sentences": [{"text": each.text, "pages": [pages[n - 1]["id"] for n in dict.fromkeys(each.sources)]} for each in kept],
        "pages": [_link(page) for page in used],
        "note": None,
    }


def _backed(said: Said, pages: list[Row]) -> bool:
    """있는 페이지를 가리키고, 그 페이지에 같은 낱말과 같은 숫자가 있는 문장만 보여 준다."""
    if not said.sources or any(not 1 <= n <= len(pages) for n in said.sources):
        return False
    texts = [page_text(pages[n - 1]) for n in said.sources]
    return wiki.shared(said.text, " ".join(texts)) > 0 and not wiki_facts.differs(said.text, None, texts)


def page_text(page: Row) -> str:
    facts = [f"{name}: {value}" for name, value in wiki_facts.rows(page["facts"])] if page["facts"] else []
    return "\n".join([page["title"], *facts, *(f"{each['section']}: {each['text']}" for each in page["sentences"])])


def _link(page: Row) -> dict[str, Any]:
    return {"id": page["id"], "kind": page["kind"], "title": page["title"]}
