"""주니어 위키의 페이지, 판본, 근거, 검색.

- 문장마다 근거(원본 번호)가 있어야 저장된다. 저장하는 길은 put() 하나다.
- 본문(마크다운)은 앱 기록과 문장에서 만들므로 근거 없는 글이 섞이지 않는다.
- 고칠 때마다 새 판본을 남긴다. 실행 취소는 이전 판본의 내용으로 새 판본을 만든다.
"""

import re
from datetime import date
from typing import Any, Literal, get_args

from psycopg.types.json import Jsonb

from app import wiki_facts
from app.ai import plain_labels
from app.db import Conn, Row
from app.forms import BadValue, Refused
from app.privacy import clean, everyone, refuse_names

Kind = Literal["event", "idea", "place", "supply", "lesson"]
SourceKind = Literal["record", "review", "discussion", "drive", "note"]
KINDS: dict[Kind, str] = {"event": "행사", "idea": "아이디어", "place": "장소와 업체", "supply": "준비물", "lesson": "배운 점"}
GOOD, BAD, NEXT, IDEAS, SUPPLIES = "좋았던 점", "아쉬웠던 점", "다음에 바꿀 점", "쓴 아이디어", "준비물과 업체"
SECTIONS: dict[Kind, tuple[str, ...]] = {
    "event": (GOOD, BAD, NEXT, IDEAS, SUPPLIES),
    "idea": ("내용", "해 본 결과", NEXT),
    "place": ("정보", "이용 기록"),
    "supply": ("목록", "참고"),
    "lesson": ("내용",),
}
SOURCE_NAMES: dict[SourceKind, str] = {
    "record": "앱 기록", "review": "후기", "discussion": "토론", "drive": "드라이브 문서", "note": "직접 작성",
}
MAX_SENTENCES = 100
MAX_TEXT = 300


def tidy(text: str) -> str:
    """저장하는 글은 한 줄이다. 제목 기호 같은 마크다운이 본문의 구조를 바꾸지 못하게 한다."""
    return " ".join(clean(text).split())


# 근거


def add_source(conn: Conn, key: str, kind: SourceKind, title: str, text: str, event_id: int | None = None) -> Row:
    """이름과 연락처를 가린 사본을 보관한다. 같은 내용은 한 번만 저장하고, 저장한 글은 고치지 않는다."""
    names = everyone(conn)
    labels: dict[str, str] = {}

    def hide(value: str) -> str:
        return plain_labels(names.hide(value, labels)).strip()

    text = hide(text)
    if not text:
        raise BadValue("근거로 남길 글이 비어 있습니다.")
    conn.execute(
        """insert into wiki_sources (key, kind, title, text, event_id) values (%s, %s, %s, %s, %s)
           on conflict (key, md5(text)) do nothing""",
        (key, kind, hide(title)[:200], text, event_id),
    )
    row = conn.execute("select * from wiki_sources where key = %s and md5(text) = md5(%s)", (key, text)).fetchone()
    assert row is not None
    return row


def sources(conn: Conn, ids: set[int]) -> dict[int, Row]:
    return {row["id"]: row for row in conn.execute("select * from wiki_sources where id = any(%s)", (list(ids),)).fetchall()}


# 저장


def put(
    conn: Conn, page_id: int | None, kind: Kind, title: str, sentences: list[dict[str, Any]], change: str, teacher_id: int, *,
    facts: dict[str, Any] | None = None, links: set[int] | None = None, event_id: int | None = None, seen: int | None = None,
) -> tuple[int, str | None]:
    """새 판본을 저장한다. (페이지 번호, 이름일 수 있는 낱말의 안내). seen은 고치는 사람이 본 판본이다."""
    title = tidy(title)
    kept = [
        {"section": each["section"], "text": tidy(each["text"]), "sources": sorted(set(each["sources"]))} for each in sentences
    ]
    if not 1 <= len(title) <= 80:
        raise BadValue("제목은 1자에서 80자까지 입력할 수 있습니다.")
    if len(kept) > MAX_SENTENCES or any(not 1 <= len(each["text"]) <= MAX_TEXT for each in kept):
        raise BadValue(f"문장은 {MAX_SENTENCES}개, 한 문장은 {MAX_TEXT}자까지 입력할 수 있습니다.")
    if any(each["section"] not in SECTIONS[kind] for each in kept):
        raise BadValue(f"'{KINDS[kind]}' 페이지에 없는 항목입니다.")
    check_sources(conn, [each["sources"] for each in kept])
    warning = refuse_names(conn, title, *(each["text"] for each in kept))
    conn.execute("select pg_advisory_xact_lock(7319)")
    if page_id is None:
        # 만들기를 실행 취소한 행사 페이지가 있으면 그 페이지를 이어서 쓴다.
        row = conn.execute(
            """insert into wiki_pages (kind, event_id) values (%s, %s)
               on conflict (event_id) do update set hidden = false returning id""",
            (kind, event_id),
        ).fetchone()
        assert row is not None
        page_id = int(row["id"])
        last = conn.execute("select coalesce(max(revision), 0) as n from wiki_revisions where page_id = %s", (page_id,)).fetchone()
        assert last is not None
        revision = int(last["n"])
    else:
        revision = newest(conn, page_id)
        if seen is not None and seen != revision:
            raise Refused("그사이 다른 선생님이 고쳤습니다. 화면을 새로 열어 주세요.")
    order = SECTIONS[kind]
    kept.sort(key=lambda each: order.index(each["section"]))
    linked = _links(conn, page_id, links or set(), facts, kept)
    _add_revision(conn, page_id, revision + 1, kind, title, facts, kept, linked, change, teacher_id)
    return page_id, warning


def check_sources(conn: Conn, cited: list[list[int]]) -> None:
    """근거가 없거나 없는 번호를 가리키는 문장은 어떤 길로도 저장하지 않는다."""
    if any(not each for each in cited):
        raise BadValue("근거가 없는 문장은 저장할 수 없습니다. 원본을 선택하거나 직접 아는 내용을 근거로 등록해 주세요.")
    wanted = {number for each in cited for number in each}
    if wanted - set(sources(conn, wanted)):
        raise BadValue("근거로 적은 원본을 찾을 수 없습니다.")


def newest(conn: Conn, page_id: int) -> int:
    row = conn.execute("select max(revision) as revision from wiki_revisions where page_id = %s", (page_id,)).fetchone()
    if row is None or row["revision"] is None:
        raise Refused("페이지를 찾을 수 없습니다.")
    return int(row["revision"])


def _links(conn: Conn, page_id: int, given: set[int], facts: dict[str, Any] | None, sentences: list[dict[str, Any]]) -> list[int]:
    """직접 고른 페이지와, 제목이 글에 나오는 페이지."""
    text = " ".join([(facts or {}).get("place") or "", *(each["text"] for each in sentences)])
    pages = conn.execute("select id, title from wiki_current where id <> %s", (page_id,)).fetchall()
    return sorted(page["id"] for page in pages if page["id"] in given or (len(page["title"]) > 1 and page["title"] in text))


def _add_revision(
    conn: Conn, page_id: int, revision: int, kind: Kind, title: str, facts: dict[str, Any] | None,
    sentences: list[dict[str, Any]], links: list[int], change: str, teacher_id: int,
) -> None:
    body = _markdown(conn, title, SECTIONS[kind], facts, sentences, links)
    conn.execute(
        """insert into wiki_revisions (page_id, revision, title, facts, sentences, links, body, change, teacher_id)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (page_id, revision, title, Jsonb(facts) if facts else None, Jsonb(sentences), links, body, change, teacher_id),
    )


def _markdown(
    conn: Conn, title: str, order: tuple[str, ...], facts: dict[str, Any] | None, sentences: list[dict[str, Any]], links: list[int]
) -> str:
    """앱을 바꾸어도 그대로 옮길 수 있는 글. 근거는 각주로 적는다."""
    parts = [f"# {title}"]
    if facts:
        parts.append("\n".join(["| 항목 | 내용 |", "| --- | --- |", *(f"| {n} | {v} |" for n, v in wiki_facts.rows(facts))]))
    for section in order:
        lines = [f"- {s['text']} " + "".join(f"[^{n}]" for n in s["sources"]) for s in sentences if s["section"] == section]
        if lines:
            parts.append(f"## {section}\n\n" + "\n".join(lines))
    if links:
        titles = conn.execute("select id, title from wiki_current where id = any(%s) order by id", (links,)).fetchall()
        parts.append("## 이어지는 페이지\n\n" + "\n".join(f"- [{row['title']}](#/wiki/{row['id']})" for row in titles))
    if cited := sources(conn, {n for s in sentences for n in s["sources"]}):
        parts.append("\n".join(f"[^{n}]: {source_name(cited[n])}" for n in sorted(cited)))
    return "\n\n".join(parts) + "\n"


def source_name(source: Row) -> str:
    return f"{SOURCE_NAMES[source['kind']]}: {tidy(source['title'])}"


def restore(conn: Conn, page_id: int, revision: int, teacher_id: int) -> int:
    """실행 취소. 그 판본의 내용으로 새 판본을 만들고 번호를 돌려준다. 0이면 만들기 전으로 돌아가 목차에서 숨긴다."""
    conn.execute("select pg_advisory_xact_lock(7319)")
    last = newest(conn, page_id)
    if revision == 0:
        conn.execute("update wiki_pages set hidden = true where id = %s", (page_id,))
        return last
    old = conn.execute(
        "select r.*, p.kind from wiki_revisions r join wiki_pages p on p.id = r.page_id where page_id = %s and revision = %s",
        (page_id, revision),
    ).fetchone()
    if old is None:
        raise Refused("이전 내용을 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    refuse_names(conn, old["title"], *(each["text"] for each in old["sentences"]))
    conn.execute("update wiki_pages set hidden = false where id = %s", (page_id,))
    _add_revision(
        conn, page_id, last + 1, old["kind"], old["title"], old["facts"], old["sentences"], old["links"],
        f"{revision}번째 저장 내용으로 복구", teacher_id,
    )
    return last + 1


# 읽기


def page(conn: Conn, page_id: int) -> Row | None:
    found = conn.execute(
        """select c.*, t.name as teacher from wiki_current c join teachers t on t.id = c.teacher_id where c.id = %s""", (page_id,)
    ).fetchone()
    if found is None:
        return None
    del found["teacher_id"]
    cited = sources(conn, {n for sentence in found["sentences"] for n in sentence["sources"]})
    found["summary"] = [{"name": name, "value": value} for name, value in wiki_facts.rows(found["facts"])] if found["facts"] else []
    found["sources"] = [{"id": n, "kind": cited[n]["kind"], "name": source_name(cited[n])} for n in sorted(cited)]
    found["links"] = _titles(conn, "id = any(%s)", found["links"])
    found["linked_from"] = _titles(conn, "%s = any(links)", page_id)
    found["sections"] = SECTIONS[found["kind"]]
    return found


def _titles(conn: Conn, where: Literal["id = any(%s)", "%s = any(links)"], value: Any) -> list[Row]:
    return conn.execute(f"select id, kind, title from wiki_current where {where} order by title, id", (value,)).fetchall()


def contents(conn: Conn) -> list[dict[str, Any]]:
    """목차. 행사는 최근 것부터, 나머지는 이름 순서."""
    rows = conn.execute(
        "select id, kind, title, event_id, facts ->> 'starts_on' as starts_on, saved_at from wiki_current order by title, id"
    ).fetchall()
    found = [{"kind": kind, "name": KINDS[kind], "pages": [row for row in rows if row["kind"] == kind]} for kind in get_args(Kind)]
    found[0]["pages"].sort(key=lambda row: row["starts_on"] or "", reverse=True)
    return found


def revisions(conn: Conn, page_id: int) -> list[Row]:
    return conn.execute(
        """select r.revision, r.title, r.change, r.saved_at, t.name as teacher, r.body from wiki_revisions r
           join teachers t on t.id = r.teacher_id where r.page_id = %s order by r.revision desc""",
        (page_id,),
    ).fetchall()


# 검색


_COMMON = ("무엇", "어떤", "어떻게", "언제", "어디", "누구", "얼마", "있었", "있나", "했던", "했나", "우리", "아이들", "선생님", "작년", "올해", "지난", "행사")
"""질문마다 나와서 페이지를 고르는 데 도움이 되지 않는 낱말."""


def words(text: str) -> set[str]:
    return {word for word in re.findall(r"[가-힣]{2,}|[a-z0-9]{2,}", clean(text).lower()) if not word.startswith(_COMMON)}


def alike(a: str, b: str) -> bool:
    """'캠프에서'와 '캠프'처럼 조사가 붙은 낱말도 같게 본다."""
    return a.startswith(b) or b.startswith(a) or (min(len(a), len(b)) > 2 and a[:-1] == b[:-1])


def shared(a: str, b: str) -> int:
    """a의 낱말 중 b에도 있는 수."""
    others = words(b)
    return sum(any(alike(word, other) for other in others) for word in words(a))


def search(conn: Conn, text: str, kind: Kind | None = None, limit: int = 20) -> list[Row]:
    """제목이 같은 페이지를 먼저, 그다음 본문에 낱말이 많은 페이지를 찾는다."""
    rows = conn.execute("select * from wiki_current where %(kind)s::text is null or kind = %(kind)s", {"kind": kind}).fetchall()
    plain = tidy(text).lower()
    scored = []
    for row in rows:
        inside = " ".join([(row["facts"] or {}).get("place") or "", *(each["text"] for each in row["sentences"])])
        score = 3 * shared(text, row["title"]) + shared(text, inside) + (10 if plain and plain in row["title"].lower() else 0)
        if score or (plain and plain in inside.lower()):
            found = next((each["text"] for each in row["sentences"] if shared(text, each["text"]) or plain in each["text"].lower()), None)
            scored.append((score, row["saved_at"], {**row, "found": found}))
    scored.sort(key=lambda each: (each[0], each[1]), reverse=True)
    return [row for _, _, row in scored[:limit]]


def similar_event(conn: Conn, name: str, event_id: int | None = None) -> Row | None:
    """이름이 가장 비슷한 지난 행사의 배운 점 세 가지와 준비물. AI를 쓰지 않는다. page_id는 그 문장이 있는 페이지다."""
    pages = conn.execute("select * from wiki_current where kind = 'event'").fetchall()
    rows = [row for row in pages if event_id is None or row["event_id"] != event_id]
    ranked = sorted(rows, key=lambda row: (shared(name, row["title"]), (row["facts"] or {}).get("starts_on") or ""), reverse=True)
    if not ranked or not shared(name, ranked[0]["title"]):
        return None
    best = ranked[0]
    order = (NEXT, BAD, GOOD)
    lessons = sorted((each for each in best["sentences"] if each["section"] in order), key=lambda each: order.index(each["section"]))
    supplies = [{"text": each["text"], "page_id": best["id"]} for each in best["sentences"] if each["section"] == SUPPLIES]
    for row in conn.execute("select id, sentences from wiki_current where kind = 'supply' and id = any(%s) order by id", (best["links"],)):
        supplies += [{"text": each["text"], "page_id": row["id"]} for each in row["sentences"] if each["section"] == "목록"]
    return {
        "page": {"id": best["id"], "title": best["title"]},
        "lessons": [{"section": each["section"], "text": each["text"], "page_id": best["id"]} for each in lessons[:3]],
        "supplies": supplies,
    }


def add_task(conn: Conn, event_id: int, page_id: int, text: str, due_on: date) -> int | None:
    """배운 점이나 준비물을 새 행사의 할 일로. 새 할 일의 번호를 돌려준다. 이미 있는 할 일이면 None."""
    found = conn.execute("select sentences from wiki_current where id = %s", (page_id,)).fetchone()
    if found is None or text not in [each["text"] for each in found["sentences"]]:
        raise Refused("페이지에서 문장을 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    title = text if len(text) <= 60 else text[:59] + "…"
    added = conn.execute(
        """insert into event_tasks (event_id, title, due_on) select %(event)s, %(title)s, %(due)s
           where not exists (select 1 from event_tasks where event_id = %(event)s and title = %(title)s)
           returning id""",
        {"event": event_id, "title": title, "due": due_on},
    ).fetchone()
    return added["id"] if added else None
