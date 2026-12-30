"""주니어 위키 화면. 모든 선생님이 읽고 묻고, 교역자와 행사 담당이 정리하고 저장한다."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints

from app import permissions, wiki, wiki_ask, wiki_check, wiki_draft, wiki_facts
from app.auth import Teacher
from app.db import Conn, Row, log_access
from app.deps import ChurchNow, Db, Me, module_on, today
from app.forms import Refused
from app.links import Links, ai_desk

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=wiki.MAX_TEXT)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Ids = Annotated[list[int], Field(max_length=50)]


def _editor(me: Me) -> Teacher:
    if not permissions.has(me, "pastor", "events"):
        raise HTTPException(403, "교역자나 행사 담당만 위키를 수정할 수 있습니다.")
    return me


def _writer(me: Me, conn: Db) -> Teacher:
    """초안을 만든 선생님은 자기 초안의 근거를 등록할 수 있다."""
    if conn.execute("select 1 from wiki_drafts where created_by = %s and state = 'review'", (me.id,)).fetchone():
        return me
    return _editor(me)


Editor = Annotated[Teacher, Depends(_editor)]
Writer = Annotated[Teacher, Depends(_writer)]


class DraftBody(BaseModel):
    materials: Annotated[list[Annotated[str, StringConstraints(max_length=600)]], Field(max_length=300)] = []
    """자료 목록의 key. 앱 기록은 항상 들어간다."""
    by_hand: bool = False
    """AI 없이 직접 쓰기."""


class SettleBody(BaseModel):
    keep: bool
    """False면 문장을 제외한다."""
    text: Text | None = None
    sources: Ids | None = None


class AddBody(BaseModel):
    page: int
    """초안 안의 페이지 순서. 0부터."""
    section: str
    text: Text
    sources: Ids


class Sentence(BaseModel):
    section: str
    text: Text
    sources: Ids


class TitleBody(BaseModel):
    title: Title
    page_id: int | None = None
    """합칠 페이지. 있으면 제목은 그 페이지의 것을 쓴다."""
    apart: bool = False
    """비슷한 제목의 페이지가 있어도 새 페이지로 둔다."""


class PageBody(BaseModel):
    title: Title
    sentences: Annotated[list[Sentence], Field(max_length=wiki.MAX_SENTENCES)]
    links: Ids = []


class NewPageBody(PageBody):
    kind: wiki.Kind


class ChangeBody(PageBody):
    revision: int
    """화면에 보이는 판본. 그사이 바뀌었으면 거절한다."""
    refresh_facts: bool = False
    """앱 기록의 날짜, 인원, 비용을 다시 채운다."""


class RestoreBody(BaseModel):
    revision: Annotated[int, Field(ge=0)]
    """돌아갈 판본. 0이면 만들기 전으로 돌아간다."""


class NoteBody(BaseModel):
    title: Title
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    event_id: int | None = None


class QuestionBody(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]


class TaskBody(BaseModel):
    page_id: int
    text: Text


def _page(conn: Conn, page_id: int) -> Row:
    found = wiki.page(conn, page_id)
    if found is None:
        raise HTTPException(404, "페이지를 찾을 수 없습니다.")
    return found


def _event(conn: Conn, event_id: int) -> Row:
    row = conn.execute("select * from events where id = %s", (event_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "행사를 찾을 수 없습니다.")
    return row


def _draft(conn: Conn, draft_id: int, me: Teacher, state: str = "review") -> Row:
    """초안은 교역자와 행사 담당, 그리고 그 초안을 만든 사람이 열고 고친다. 저장은 교역자와 행사 담당만 한다."""
    row = wiki_draft.lock(conn, draft_id)
    if row is None or row["created_by"] != me.id:
        _editor(me)
    if row is None or row["state"] != state:
        raise HTTPException(404, "작성 중인 초안을 찾을 수 없습니다.")
    return row


def _show_draft(conn: Conn, draft_id: int, me: Teacher, warning: str | None = None) -> dict[str, Any]:
    can_save = permissions.has(me, "pastor", "events")
    return wiki_draft.show(conn, _draft(conn, draft_id, me)) | {"warning": warning, "can_save": can_save}


def wiki_router(links: Links) -> APIRouter:
    api = APIRouter(prefix="/api/wiki", dependencies=[module_on("wiki")])

    # 페이지

    @api.get("")
    def read_contents(me: Me, conn: Db) -> dict[str, Any]:
        can_edit = permissions.has(me, "pastor", "events")
        drafts = conn.execute(
            """select d.id, d.event_id, d.discussion_id, d.created_at, d.body #>> '{pages,0,title}' as title
               from wiki_drafts d where d.state = 'review' and (%s or d.created_by = %s) order by d.id desc""",
            (can_edit, me.id),
        ).fetchall()
        return {"contents": wiki.contents(conn), "drafts": drafts, "can_edit": can_edit}

    @api.get("/search")
    def search(q: Annotated[str, Query(min_length=1, max_length=100)], me: Me, conn: Db, kind: wiki.Kind | None = None) -> list[Row]:
        return [{key: row[key] for key in ("id", "kind", "title", "found")} for row in wiki.search(conn, q, kind)]

    @api.post("/pages", status_code=201)
    def add_page(body: NewPageBody, me: Editor, conn: Db) -> dict[str, Any]:
        if body.kind == "event":
            raise Refused("행사 페이지는 행사 정리에서 만듭니다.")
        page_id, warning = wiki.put(
            conn, None, body.kind, body.title, [each.model_dump() for each in body.sentences], "직접 작성", me.id, links=set(body.links)
        )
        return _page(conn, page_id) | {"warning": warning}

    @api.get("/pages/{page_id}")
    def read_page(page_id: int, me: Me, conn: Db) -> dict[str, Any]:
        return _page(conn, page_id) | {"can_edit": permissions.has(me, "pastor", "events")}

    @api.put("/pages/{page_id}")
    def change_page(page_id: int, body: ChangeBody, me: Editor, conn: Db) -> dict[str, Any]:
        page = _page(conn, page_id)
        facts = page["facts"]
        if body.refresh_facts and page["event_id"]:
            facts = wiki_facts.facts(wiki_facts.event_record(conn, page["event_id"]))
        _, warning = wiki.put(
            conn, page_id, page["kind"], body.title, [each.model_dump() for each in body.sentences], "직접 수정", me.id,
            facts=facts, links=set(body.links), seen=body.revision,
        )
        return _page(conn, page_id) | {"warning": warning}

    @api.get("/pages/{page_id}/revisions")
    def read_revisions(page_id: int, me: Me, conn: Db) -> list[Row]:
        return wiki.revisions(conn, page_id)

    @api.post("/pages/{page_id}/restore")
    def restore(page_id: int, body: RestoreBody, me: Editor, conn: Db) -> dict[str, bool]:
        wiki.restore(conn, page_id, body.revision, me.id)
        log_access(conn, me.id, "위키 실행 취소", f"{page_id}:{body.revision}")
        return {"ok": True}

    # 원본

    @api.get("/sources/{source_id}")
    def read_source(source_id: int, me: Me, conn: Db) -> Row:
        row = wiki.sources(conn, {source_id}).get(source_id)
        if row is None:
            raise HTTPException(404, "원본을 찾을 수 없습니다.")
        return {key: row[key] for key in ("id", "kind", "title", "text", "event_id", "created_at")}

    @api.post("/sources", status_code=201)
    def add_note(body: NoteBody, me: Writer, conn: Db) -> dict[str, int]:
        """선생님이 직접 아는 내용을 근거로 등록한다."""
        if body.event_id is not None:
            _event(conn, body.event_id)
        return {"id": wiki.add_source(conn, f"note:{me.id}", "note", body.title, body.text, body.event_id)["id"]}

    # 행사 정리

    @api.get("/events/{event_id}/materials")
    def read_materials(event_id: int, me: Editor, conn: Db) -> dict[str, Any]:
        _event(conn, event_id)
        return wiki_draft.materials(conn, event_id, links.events(conn))

    @api.post("/events/{event_id}/draft", status_code=201)
    def draft(event_id: int, body: DraftBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        _event(conn, event_id)
        desk = ai_desk(links, conn, church, me.id)
        drive = links.events(conn) if any(key.startswith("drive:") for key in body.materials) else None
        return _show_draft(conn, wiki_draft.draft_event(desk, event_id, body.materials, body.by_hand, drive, me), me)

    @api.get("/drafts/{draft_id}")
    def read_draft(draft_id: int, me: Me, conn: Db) -> dict[str, Any]:
        return _show_draft(conn, draft_id, me)

    @api.put("/drafts/{draft_id}/pages/{place}")
    def set_title(draft_id: int, place: int, body: TitleBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = wiki_draft.set_title(conn, _draft(conn, draft_id, me), place, body.title, body.page_id, body.apart)
        return _show_draft(conn, draft_id, me, warning)

    @api.put("/drafts/{draft_id}/sentences/{sentence_id}")
    def settle(draft_id: int, sentence_id: int, body: SettleBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = wiki_draft.settle_sentence(conn, _draft(conn, draft_id, me), sentence_id, body.keep, body.text, body.sources)
        return _show_draft(conn, draft_id, me, warning)

    @api.post("/drafts/{draft_id}/sentences", status_code=201)
    def add_sentence(draft_id: int, body: AddBody, me: Me, conn: Db) -> dict[str, Any]:
        warning = wiki_draft.add_sentence(conn, _draft(conn, draft_id, me), body.page, body.section, body.text, body.sources)
        return _show_draft(conn, draft_id, me, warning)

    @api.post("/drafts/{draft_id}/save")
    def save(draft_id: int, me: Editor, conn: Db) -> dict[str, list[int]]:
        return {"pages": wiki_draft.save(conn, _draft(conn, draft_id, me), me)}

    @api.post("/drafts/{draft_id}/undo")
    def undo(draft_id: int, me: Editor, conn: Db) -> dict[str, Any]:
        """저장의 실행 취소."""
        wiki_draft.undo(conn, _draft(conn, draft_id, me, "saved"), me)
        log_access(conn, me.id, "위키 실행 취소", f"초안:{draft_id}")
        return _show_draft(conn, draft_id, me)

    @api.delete("/drafts/{draft_id}")
    def remove(draft_id: int, me: Me, conn: Db) -> dict[str, bool]:
        wiki_draft.remove(conn, _draft(conn, draft_id, me))
        return {"ok": True}

    # 활용

    @api.post("/ask")
    def ask(body: QuestionBody, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return wiki_ask.ask(ai_desk(links, conn, church, me.id), body.question, today())

    @api.get("/similar")
    def read_similar(name: Annotated[str, Query(min_length=1, max_length=100)], me: Me, conn: Db, event_id: int | None = None) -> Row | None:
        return wiki.similar_event(conn, name, event_id)

    @api.post("/events/{event_id}/tasks", status_code=201)
    def add_task(event_id: int, body: TaskBody, me: Me, conn: Db) -> dict[str, Any]:
        """id는 새로 등록한 할 일의 번호. 실행 취소할 때 쓴다."""
        starts_on = wiki_facts.facts(wiki_facts.event_record(conn, _event(conn, event_id)["id"]))["starts_on"]
        due = wiki_draft.default_due(starts_on, today())
        task_id = wiki.add_task(conn, event_id, body.page_id, body.text, due)
        return {"added": task_id is not None, "id": task_id}

    @api.get("/check")
    def read_check(me: Editor, conn: Db) -> Row | None:
        return wiki_check.latest(conn)

    return api
