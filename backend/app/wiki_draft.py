"""행사와 토론을 정리하는 초안: 자료 모음 → AI 초안 → 확인할 문장 → 저장.

근거가 없거나 자료에 없는 번호를 적은 문장은 초안에 넣지 않는다.
사람은 확인할 이유(reasons)가 있는 문장만 읽는다. 모두 확인해야 저장된다.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from psycopg.types.json import Jsonb
from pydantic import Field, StringConstraints

from app import ai, documents, todos, wiki, wiki_facts
from app.auth import Teacher
from app.db import Conn, Row
from app.forms import BadValue, Form, Refused
from app.intake import receiver
from app.privacy import clean, everyone, refuse_names
from app.sources import DocumentSource, Entry, SourceError
from app.wiki import SECTIONS, Kind, SourceKind

MAX_DOCUMENT = 20_000
DISCUSSION_DAYS = 120
RELATED = 5
REASONS = {
    "name": "이름이나 연락처를 가렸습니다",
    "number": "숫자가 앱 기록이나 근거와 다릅니다",
    "single": "한 사람의 후기에만 있습니다",
    "basis": "근거로 적은 자료에서 같은 내용을 찾지 못했습니다",
}
_HIDDEN = ("[이름]", "[전화번호]", "[이메일]", "[주소]", "[계좌번호]")

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=wiki.MAX_TEXT)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class EventSentence(Form):
    section: Literal["좋았던 점", "아쉬웠던 점", "다음에 바꿀 점", "쓴 아이디어", "준비물과 업체"]
    text: Line
    sources: list[int]


class Change(Form):
    kind: Literal["idea", "place", "supply"]
    title: Title
    section: Literal["내용", "해 본 결과", "다음에 바꿀 점", "정보", "이용 기록", "목록", "참고"]
    old: Annotated[str, StringConstraints(max_length=wiki.MAX_TEXT)]
    text: Line
    sources: list[int]


class EventDraft(Form):
    sentences: Annotated[list[EventSentence], Field(max_length=60)]
    changes: Annotated[list[Change], Field(max_length=30)]


class IdeaSentence(Form):
    section: Literal["내용", "해 본 결과", "다음에 바꿀 점"]
    text: Line
    sources: list[int]


class IdeaDraft(Form):
    title: Title
    sentences: Annotated[list[IdeaSentence], Field(max_length=20)]


@dataclass(frozen=True)
class Written:
    """AI가 쓴 문장 하나. sources는 자료의 순서 번호(1부터)다."""

    kind: Kind
    title: str
    section: str
    text: str
    sources: list[int]
    old: str = ""


# 자료 모음


def materials(conn: Conn, event_id: int, drive: DocumentSource | None) -> dict[str, Any]:
    """담당자가 고를 자료의 목록. on이 False인 자료는 직접 골라야 들어간다."""
    event = wiki_facts.event_record(conn, event_id)
    names = everyone(conn)

    def shown(text: str) -> str:
        return ai.plain_labels(names.hide(text, {}))

    items = [{"key": "record", "kind": "record", "title": "앱 기록", "text": record_text(event), "on": True, "problem": None}]
    for review in event.get("reviews") or []:
        items.append({
            "key": f"review:{review['id']}", "kind": "review", "title": shown(review["question"]), "text": shown(review["text"]),
            "on": True, "problem": None,
        })
    for talk in _finished_talks(conn):
        items.append({
            "key": f"discussion:{talk['id']}", "kind": "discussion", "title": shown(talk["question"]), "text": shown(talk["title"]),
            "on": wiki.shared(event["name"], talk["question"]) > 0, "problem": None,
        })
    note = None
    try:
        for entry in _event_files(conn, event_id, drive):
            problem = "파일 이름에 사람 이름이 있습니다" if names.find(entry.name).sure else None if _readable(entry) else "글을 읽을 수 없는 형식입니다"
            items.append({
                "key": f"drive:{entry.id}", "kind": "drive", "title": shown(entry.name), "text": "", "on": False, "problem": problem,
            })
    except SourceError:
        note = "구글 드라이브에 연결하지 못해 문서를 불러오지 못했습니다."
    return {"event": {"id": event_id, "name": event["name"]}, "materials": items, "note": note}


def _event_files(conn: Conn, event_id: int, drive: DocumentSource | None) -> list[Entry]:
    event = conn.execute("select * from events where id = %s", (event_id,)).fetchone()
    if drive is None or event is None or not event["folder_id"]:
        return []
    return [entry for entry in drive.children([event["folder_id"]]) if not entry.is_folder]


def _readable(entry: Entry) -> bool:
    return entry.mime in (documents.GOOGLE + "document", documents.GOOGLE + "presentation", documents.SHEET, documents.XLSX, "text/plain")


def _document_text(drive: DocumentSource, entry: Entry) -> str:
    # 구글 문서와 슬라이드는 글자만 받는다. https://developers.google.com/workspace/drive/api/guides/ref-export-formats
    if (entry.size or 0) > documents.MAX_FILE:
        raise Refused("50MB보다 큰 파일은 근거로 쓸 수 없습니다.")
    if entry.mime in (documents.SHEET, documents.XLSX):
        data = drive.export(entry.id, documents.XLSX) if entry.mime == documents.SHEET else drive.download(entry.id)
        return "\n".join(" | ".join(filter(None, row)) for sheet in documents.tables(data) for row in sheet["rows"])
    data = drive.download(entry.id) if entry.mime == "text/plain" else drive.export(entry.id, "text/plain")
    try:
        if data.startswith(b"%PDF"):
            raise ValueError
        return data.decode("utf-8-sig").replace("\0", "")
    except ValueError:
        raise Refused(f"'{entry.name}'의 글을 읽을 수 없습니다. 이 자료를 제외해 주세요.") from None


def record_text(record: Row) -> str:
    lines = [f"행사: {record['name']}", *(f"{name}: {value}" for name, value in wiki_facts.rows(wiki_facts.facts(record)))]
    lines += [f"업체: {each['name']} ({each['kind']})" for each in record.get("suppliers") or []]
    return "\n".join(lines)


def _finished_talks(conn: Conn, talk_id: int | None = None) -> list[Row]:
    return conn.execute(
        """select d.*, r.title, r.look_for, r.due_on, r.result, r.note from discussions d join trials r on r.discussion_id = d.id
           where (%(id)s::bigint is null and d.created_at > now() - %(days)s * interval '1 day') or d.id = %(id)s order by d.id desc limit 20""",
        {"id": talk_id, "days": DISCUSSION_DAYS},
    ).fetchall()


def _talk_text(conn: Conn, talk: Row) -> str:
    """토론의 결정과 결과. 쓴 사람의 이름은 읽지 않는다."""
    cards = conn.execute("select id, text from cards where discussion_id = %s and idea = %s order by id", (talk["id"], talk["chosen"]))
    chosen = cards.fetchall()
    replies = conn.execute(
        "select reply from card_deliveries where card_id = any(%s) and reply is not null order by md5(card_id::text || teacher_id)",
        ([card["id"] for card in chosen],),
    ).fetchall()
    worries = conn.execute("select text from worries where discussion_id = %s and idea = %s order by id", (talk["id"], talk["chosen"]))
    results = {"keep": "계속", "fix": "고치기", "stop": "그만"}
    lines = [f"질문: {talk['question']}", *(f"조건: {limit}" for limit in talk["limits"])]
    lines += [f"고른 아이디어: {card['text']}" for card in chosen]
    lines += [f"덧붙인 생각: {row['reply']}" for row in replies]
    lines += [f"고른 이유: {talk['reason']}", *(f"걱정: {row['text']}" for row in worries)]
    lines += [f"해 볼 일: {talk['title']}", f"확인할 것: {talk['look_for']}"]
    if talk["result"]:
        lines.append(f"해 본 결과: {results[talk['result']]}. {talk['note']}")
    return "\n".join(lines)


def _collect(conn: Conn, event_id: int, record: Row, keys: list[str], drive: DocumentSource | None) -> list[Row]:
    """고른 자료를 원본으로 보관한다. 앱 기록은 항상 들어간다."""
    found = [wiki.add_source(conn, f"record:{event_id}", "record", f"{record['name']} 앱 기록", record_text(record), event_id)]
    left = set(keys) - {"record"}
    for review in record.get("reviews") or []:
        if (key := f"review:{review['id']}") in left:
            left.discard(key)
            found.append(wiki.add_source(conn, key, "review", review["question"], review["text"], event_id))
    for key in sorted(each for each in left if each.startswith("discussion:") and each[11:].isdecimal()):
        for talk in _finished_talks(conn, int(key[11:])):
            left.discard(key)
            found.append(wiki.add_source(conn, key, "discussion", talk["question"], _talk_text(conn, talk), event_id))
    if any(key.startswith("drive:") for key in left):
        names = everyone(conn)
        for entry in _event_files(conn, event_id, drive):
            if (key := f"drive:{entry.id}") not in left:
                continue
            assert drive is not None
            left.discard(key)
            if not _readable(entry):
                raise Refused(f"'{entry.name}'은(는) 글을 읽을 수 없는 형식입니다. 이 자료를 제외해 주세요.")
            text = _document_text(drive, entry)[:MAX_DOCUMENT]
            if names.find(clean(f"{entry.name}\n{text}")).sure:
                raise Refused("사람 이름이나 연락처가 든 드라이브 문서는 근거로 쓸 수 없습니다. 이름을 지우거나 이 자료를 제외해 주세요.")
            found.append(wiki.add_source(conn, key, "drive", entry.name, text, event_id))
    if left:
        raise Refused("고른 자료를 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    return found


# 초안


def draft_event(desk: ai.Desk, event_id: int, keys: list[str], by_hand: bool, drive: DocumentSource | None, me: Teacher) -> int:
    conn = desk.conn
    _none_open(conn, "event_id", event_id)
    record = wiki_facts.event_record(conn, event_id)
    facts = wiki_facts.facts(record)
    sources = _collect(conn, event_id, record, keys, drive)
    old = conn.execute("select id, revision, title, sentences from wiki_current where event_id = %s", (event_id,)).fetchone()
    related = [] if by_hand else _related(conn, sources, facts)
    written = [] if by_hand else write_event(desk, sources, related)
    page = _new_page("event", old["title"] if old else f"{facts['starts_on'][:4]} {record['name']}", old, facts)
    if old:
        # 다시 정리할 때도 이미 저장한 문장은 남긴다. 새 문장만 확인한다.
        page["sentences"] = [{**each, "old": None, "reasons": [], "state": "ok", "by_ai": False} for each in old["sentences"]]
    pages, dropped = arrange([page], written, sources, facts, related)
    return _save_draft(conn, "event_id", event_id, pages, dropped, me)


def draft_discussion(desk: ai.Desk, talk: Row, by_hand: bool, me: Teacher) -> int:
    conn = desk.conn
    _none_open(conn, "discussion_id", talk["id"])
    finished = _finished_talks(conn, talk["id"])
    if not finished:
        raise Refused("실행 계획까지 마친 토론만 정리할 수 있습니다.")
    source = wiki.add_source(conn, f"discussion:{talk['id']}", "discussion", talk["question"], _talk_text(conn, finished[0]))
    title, written = str(finished[0]["title"])[:80], []
    if not by_hand:
        found = ai.ask(desk, "discussion_draft", [ai.Material("토론", source["text"])], IdeaDraft).value
        title = found.title
        written = [Written("idea", title, each.section, each.text, each.sources) for each in found.sentences]
    ideas = conn.execute("select * from wiki_current where kind = 'idea'").fetchall()
    pages, dropped = arrange([], written, [source], None, ideas)
    if not pages:
        pages = [_new_page("idea", title, None, None)]
    return _save_draft(conn, "discussion_id", talk["id"], pages, dropped, me)


def write_event(desk: ai.Desk, sources: list[Row], related: list[Row]) -> list[Written]:
    given = [ai.Material(wiki.SOURCE_NAMES[each["kind"]], f"{each['title']}\n{each['text']}") for each in sources]
    pages = [ai.Material("위키 페이지", _page_text(each)) for each in related]
    found = ai.ask(desk, "event_draft", given + pages, EventDraft).value
    return [Written("event", "", each.section, each.text, each.sources) for each in found.sentences] + [
        Written(each.kind, each.title, each.section, each.text, each.sources, each.old) for each in found.changes
    ]


def _page_text(page: Row) -> str:
    return f"{page['kind']}: {page['title']}\n" + "\n".join(f"{each['section']}: {each['text']}" for each in page["sentences"])


def _related(conn: Conn, sources: list[Row], facts: dict[str, Any]) -> list[Row]:
    """자료에 제목이 나오는 페이지를 먼저, 그다음 낱말이 많이 겹치는 페이지."""
    text = " ".join([facts["place"] or "", *(each["text"] for each in sources)])
    pages = conn.execute("select * from wiki_current where kind in ('idea', 'place', 'supply') order by id").fetchall()
    scored = [(5 * (page["title"] in text) + wiki.shared(page["title"], text), page) for page in pages]
    return [page for score, page in sorted(scored, key=lambda each: -each[0]) if score][:RELATED]


def _new_page(kind: Kind, title: str, old: Row | None, facts: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "page_id": old["id"] if old else None, "revision": old["revision"] if old else None, "kind": kind, "title": title,
        "facts": facts, "sentences": [],
    }


def arrange(
    pages: list[dict[str, Any]], written: list[Written], sources: list[Row], facts: dict[str, Any] | None, related: list[Row]
) -> tuple[list[dict[str, Any]], int]:
    """AI의 문장을 페이지마다 나누고 확인할 이유를 붙인다. 근거 번호가 맞지 않는 문장은 버리고 그 수를 돌려준다."""
    dropped = 0
    for each in written:
        cited = [sources[n - 1] for n in dict.fromkeys(each.sources) if 1 <= n <= len(sources)]
        # 맞는 번호와 없는 번호를 섞어 쓴 문장도 믿지 않는다.
        if not cited or len(cited) != len(set(each.sources)) or each.section not in SECTIONS[each.kind]:
            dropped += 1
            continue
        title = wiki.tidy(each.title)
        page = next((p for p in pages if p["kind"] == each.kind and (each.kind == "event" or _same_title(p["title"], title))), None)
        if page is None:
            old = next((row for row in related if row["kind"] == each.kind and _same_title(row["title"], title)), None)
            page = _new_page(each.kind, old["title"] if old else title, old, None)
            pages.append(page)
        text = wiki.tidy(each.text)
        if any(kept["text"] == text for kept in page["sentences"]):
            continue
        found = reasons(text, cited, facts)
        page["sentences"].append({
            "section": each.section, "text": text, "sources": [source["id"] for source in cited], "old": wiki.tidy(each.old) or None,
            "reasons": found, "state": "open" if found else "ok", "by_ai": True,
        })
    return pages, dropped


def _same_title(a: str, b: str) -> bool:
    return "".join(a.split()).lower() == "".join(b.split()).lower()


def _similar(a: str, b: str) -> int:
    """제목의 낱말 절반 이상이 겹치면 그 수, 아니면 0."""
    both = wiki.shared(a, b)
    return both if 2 * both >= max(len(wiki.words(a)), len(wiki.words(b))) else 0


def title_ask(conn: Conn, page: dict[str, Any]) -> dict[str, Any] | None:
    """저장하기 전에 사람이 정할 제목. 'name'은 가린 이름이 있는 제목, 'similar'는 비슷한 제목의 페이지가 있는 제목이다."""
    if page["page_id"] or (page["sentences"] and all(each["state"] == "out" for each in page["sentences"])):
        return None
    if any(label in page["title"] for label in _HIDDEN):
        return {"reason": "name", "page": None}
    if page["kind"] == "event" or page.get("apart"):
        return None
    others = conn.execute("select id, title from wiki_current where kind = %s order by id", (page["kind"],)).fetchall()
    best = max(others, key=lambda each: _similar(page["title"], each["title"]), default=None)
    # 제목이 같은 페이지에는 묻지 않고 더한다.
    if best is None or not _similar(page["title"], best["title"]) or any(_same_title(page["title"], each["title"]) for each in others):
        return None
    return {"reason": "similar", "page": best}


def reasons(text: str, cited: list[Row], facts: dict[str, Any] | None) -> list[str]:
    """사람이 확인해야 하는 이유. 없으면 빈 목록."""
    backing = [source for source in cited if wiki.shared(text, source["text"])]
    checks = {
        "name": any(label in text for label in _HIDDEN),
        "number": wiki_facts.differs(text, facts, [source["text"] for source in cited]),
        "single": len(backing) == 1 and backing[0]["kind"] == "review",
        "basis": not backing,
    }
    return [name for name, wanted in checks.items() if wanted]


def _none_open(conn: Conn, column: Literal["event_id", "discussion_id"], owner: int) -> None:
    if conn.execute(f"select 1 from wiki_drafts where {column} = %s and state = 'review'", (owner,)).fetchone():
        raise Refused("작성 중인 초안이 이미 있습니다. 그 초안을 저장하거나 삭제한 뒤 다시 시도해 주세요.")


def _save_draft(
    conn: Conn, column: Literal["event_id", "discussion_id"], owner: int, pages: list[dict[str, Any]], dropped: int, me: Teacher
) -> int:
    number = 0
    for page in pages:
        for sentence in page["sentences"]:
            sentence["id"] = number = number + 1
    row = conn.execute(
        f"insert into wiki_drafts ({column}, body, created_by) values (%s, %s, %s) on conflict do nothing returning id",
        (owner, Jsonb({"pages": pages, "dropped": dropped}), me.id),
    ).fetchone()
    if row is None:
        raise Refused("다른 선생님이 같은 초안을 먼저 만들었습니다. 화면을 새로 열어 주세요.")
    _ask_someone(conn, row["id"])
    return int(row["id"])


def _ask_someone(conn: Conn, draft_id: int) -> None:
    todos.add(conn, f"wiki:draft:{draft_id}", "문서", "위키 초안 확인", f"#/wiki/drafts/{draft_id}", receiver(conn))


# 확인과 저장


def lock(conn: Conn, draft_id: int) -> Row | None:
    return conn.execute("select * from wiki_drafts where id = %s for update", (draft_id,)).fetchone()


def show(conn: Conn, draft: Row) -> dict[str, Any]:
    pages = draft["body"]["pages"]
    cited = wiki.sources(conn, {n for page in pages for each in page["sentences"] for n in each["sources"]})
    if draft["event_id"]:
        # 아직 어떤 문장에도 쓰지 않은 자료도 근거로 고를 수 있다.
        rows = conn.execute("select * from wiki_sources where event_id = %s", (draft["event_id"],))
        cited |= {row["id"]: row for row in rows}
    elif draft["discussion_id"]:
        rows = conn.execute("select * from wiki_sources where key = %s", (f"discussion:{draft['discussion_id']}",))
        cited |= {row["id"]: row for row in rows}
    asks = [title_ask(conn, page) for page in pages]
    return {
        "id": draft["id"], "event_id": draft["event_id"], "discussion_id": draft["discussion_id"],
        "pages": [
            {
                **page, "sections": SECTIONS[page["kind"]], "ask": ask,
                "summary": [{"name": n, "value": v} for n, v in wiki_facts.rows(page["facts"])] if page["facts"] else [],
            }
            for page, ask in zip(pages, asks, strict=True)
        ],
        "left": sum(each["state"] == "open" for page in pages for each in page["sentences"]),
        "titles_left": sum(ask is not None for ask in asks),
        "dropped": draft["body"]["dropped"],
        "reason_names": REASONS,
        "sources": [
            {"id": n, "kind": cited[n]["kind"], "name": wiki.source_name(cited[n]), "text": cited[n]["text"]} for n in sorted(cited)
        ],
    }


def settle_sentence(
    conn: Conn, draft: Row, sentence_id: int, keep: bool, text: str | None, sources: list[int] | None
) -> str | None:
    """문장 하나를 확인하거나 고치거나 제외한다. 제외한 문장을 그대로 다시 넣으면 제외하기 전의 상태로 돌아온다."""
    sentence = next((each for page in draft["body"]["pages"] for each in page["sentences"] if each["id"] == sentence_id), None)
    if sentence is None:
        raise Refused("문장을 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    warning, state = None, sentence["state"]
    if state == "out" and keep and text is None and sources is None:
        # 상태를 남기지 않은 이전 초안은 확인할 이유가 있는지로 정한다.
        sentence["state"] = sentence.pop("before", "open" if sentence["reasons"] else "ok")
        _store(conn, draft)
        return None
    if keep:
        written: str = wiki.tidy(text) if text is not None else sentence["text"]
        cited: list[int] = sources if sources is not None else sentence["sources"]
        wiki.check_sources(conn, [cited])
        warning = refuse_names(conn, written)
        sentence.update({"text": written, "sources": cited})
    elif state != "out":
        sentence["before"] = state
    sentence["state"] = "done" if keep else "out"
    _store(conn, draft)
    return warning


def set_title(conn: Conn, draft: Row, place: int, title: str, page_id: int | None, apart: bool) -> str | None:
    """초안에 있는 페이지의 제목을 고치거나, 이미 있는 페이지(page_id)에 합친다. apart는 비슷한 페이지와 따로 두기로 한 것이다."""
    pages = draft["body"]["pages"]
    if not 0 <= place < len(pages):
        raise Refused("페이지를 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    page, title = pages[place], wiki.tidy(title)
    joined, warning = None, None
    if page_id is None:
        if any(label in title for label in _HIDDEN):
            raise BadValue("제목에서 가린 이름의 자리를 다른 말로 바꿔 주세요.")
        warning = refuse_names(conn, title)
    if page["kind"] != "event":
        rows = conn.execute("select id, revision, title from wiki_current where kind = %s order by id", (page["kind"],)).fetchall()
        joined = next((row for row in rows if (row["id"] == page_id if page_id else _same_title(row["title"], title))), None)
        if page_id and joined is None:
            raise Refused("합칠 페이지를 찾을 수 없습니다. 화면을 새로 열어 주세요.")
        page.update({"page_id": joined["id"] if joined else None, "revision": joined["revision"] if joined else None, "apart": apart})
    page["title"] = joined["title"] if joined else title
    _store(conn, draft)
    return warning


def add_sentence(conn: Conn, draft: Row, place: int, section: str, text: str, sources: list[int]) -> str | None:
    """사람이 직접 쓴 문장. place는 초안 안의 페이지 순서(0부터)다."""
    pages = draft["body"]["pages"]
    if not 0 <= place < len(pages) or section not in SECTIONS[pages[place]["kind"]]:
        raise BadValue("문장을 넣을 항목을 다시 선택해 주세요.")
    wiki.check_sources(conn, [sources])
    warning = refuse_names(conn, text)
    number = max((each["id"] for page in pages for each in page["sentences"]), default=0) + 1
    pages[place]["sentences"].append({
        "id": number, "section": section, "text": wiki.tidy(text), "sources": sources, "old": None, "reasons": [], "state": "done",
        "by_ai": False,
    })
    _store(conn, draft)
    return warning


def _store(conn: Conn, draft: Row) -> None:
    conn.execute("update wiki_drafts set body = %s where id = %s", (Jsonb(draft["body"]), draft["id"]))


def save(conn: Conn, draft: Row, me: Teacher) -> list[int]:
    """확인을 마친 초안을 위키에 저장한다. 저장한 페이지는 서로 연결된다."""
    pages = draft["body"]["pages"]
    left = sum(each["state"] == "open" for page in pages for each in page["sentences"])
    if left:
        raise Refused(f"확인할 문장이 {left}개 남았습니다.")
    if titles := sum(title_ask(conn, page) is not None for page in pages):
        raise Refused(f"제목을 확인할 페이지가 {titles}개 남았습니다.")
    saved: list[int] = []
    before: dict[int, int] = {}
    # 행사 페이지를 마지막에 저장해 함께 바뀐 페이지로 가는 길을 만든다.
    for page in sorted(pages, key=lambda each: each["kind"] == "event"):
        kept = [each for each in page["sentences"] if each["state"] in ("ok", "done")]
        if not kept and page["kind"] != "event":
            continue
        event_id = draft["event_id"] if page["kind"] == "event" else None
        now = _current(conn, page, event_id)
        merged = kept if page["kind"] == "event" else _merge(now["sentences"] if now else [], kept)
        change = "초안에서 저장" if now is None else "초안의 내용 추가"
        links = (set(saved) if page["kind"] == "event" else set()) | (set(now["links"]) if now else set())
        page_id, _ = wiki.put(
            conn, now["id"] if now else None, page["kind"], now["title"] if now and page["kind"] != "event" else page["title"], merged,
            change, me.id, facts=page["facts"] or (now["facts"] if now else None), links=links, event_id=event_id,
            seen=page["revision"] if page["kind"] == "event" else None,
        )
        if page_id not in saved:
            saved.append(page_id)
            before[page_id] = now["revision"] if now else 0
    if not saved:
        raise Refused("저장할 문장이 없습니다.")
    draft["body"]["saved"] = [{"page_id": each, "before": before[each], "after": wiki.newest(conn, each)} for each in saved]
    _store(conn, draft)
    conn.execute("update wiki_drafts set state = 'saved' where id = %s", (draft["id"],))
    todos.clear(conn, f"wiki:draft:{draft['id']}")
    return saved


def undo(conn: Conn, draft: Row, me: Teacher) -> None:
    """저장을 실행 취소한다. 페이지는 저장하기 전으로, 초안은 확인한 표시까지 그대로 돌아온다."""
    for column in ("event_id", "discussion_id"):
        if draft[column]:
            _none_open(conn, column, draft[column])
    body = draft["body"]
    for each in body.get("saved") or []:
        now = conn.execute("select revision from wiki_current where id = %s", (each["page_id"],)).fetchone()
        if now is None or now["revision"] != each["after"]:
            raise Refused("저장한 뒤에 다른 선생님이 고쳤습니다. 실행 취소하지 않고 지금 내용을 그대로 두었습니다.")
    for each in body.pop("saved", []):
        revision = wiki.restore(conn, each["page_id"], each["before"], me.id)
        for page in body["pages"]:
            if page["page_id"] == each["page_id"]:
                page["revision"] = revision
    _store(conn, draft)
    conn.execute("update wiki_drafts set state = 'review' where id = %s", (draft["id"],))
    _ask_someone(conn, draft["id"])


def _current(conn: Conn, page: dict[str, Any], event_id: int | None) -> Row | None:
    """지금의 페이지. 초안을 만든 뒤 같은 제목의 페이지가 생겼으면 그 페이지에 더한다."""
    if event_id is not None:
        return conn.execute("select * from wiki_current where event_id = %s", (event_id,)).fetchone()
    rows = conn.execute("select * from wiki_current where kind = %s order by id", (page["kind"],)).fetchall()
    return next((row for row in rows if row["id"] == page["page_id"] or _same_title(row["title"], page["title"])), None)


def _merge(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """이전 문장을 바꾸거나 새 문장을 더한다. 그사이 이전 문장이 없어졌으면 더한다."""
    merged = [dict(each) for each in old]
    for each in new:
        same = next((kept for kept in merged if each["old"] and kept["text"] == each["old"]), None)
        twin = next((kept for kept in merged if kept["text"] == each["text"]), None)
        if twin is not None and same is None:
            twin["sources"] = [*twin["sources"], *each["sources"]]  # 같은 문장은 근거만 더한다.
        elif same is None:
            merged.append(each)
        else:
            same.update({"section": each["section"], "text": each["text"], "sources": each["sources"]})
    return merged


def remove(conn: Conn, draft: Row) -> None:
    conn.execute("delete from wiki_drafts where id = %s", (draft["id"],))
    todos.clear(conn, f"wiki:draft:{draft['id']}")


def default_due(starts_on: str, today: date) -> date:
    """배운 점으로 만든 할 일은 행사 일주일 전까지."""
    return max(today, date.fromisoformat(starts_on) - timedelta(days=7))
