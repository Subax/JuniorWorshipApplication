"""예배 자막과 주일 준비판. 교역자와 방송반이 고치고, 담임과 행사 담당은 보기만 한다."""

from datetime import date
from typing import Annotated, Any
from urllib.parse import quote

import psycopg
from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, StringConstraints

from app import auth, captions, manuscript, permissions, preferences, songs, studio, sunday
from app.auth import Teacher
from app.config import Church, Short
from app.db import Conn, Row, log_access
from app.deps import ChurchNow, Db, Me, module_on, now, today
from app.forms import BadValue
from app.manuscript import Kind
from app.privacy import refuse_names

MAX_FILE = 100_000
Long = Annotated[str, StringConstraints(max_length=captions.MAX_TEXT)]


def _viewer(me: Me) -> Teacher:
    if not permissions.has(me, "pastor", "homeroom", "events", "broadcast"):
        raise HTTPException(403, "교역자, 담임, 행사 담당, 방송반만 볼 수 있습니다.")
    return me


def _edits(me: Teacher) -> bool:
    return permissions.has(me, "pastor", "broadcast")


def _editor(me: Me) -> Teacher:
    if not _edits(me):
        raise HTTPException(403, "교역자나 방송반만 수정할 수 있습니다.")
    return me


Viewer = Annotated[Teacher, Depends(_viewer)]
Editor = Annotated[Teacher, Depends(_editor)]


class Seen(BaseModel):
    revision: int | None = None
    """고칠 때 화면에 보이던 판. 보내면 그사이 바뀌었을 때 409로 거절한다."""


class SlideBody(Seen):
    body: Long
    """< > 구절은 빨간 글씨. 빈 줄을 넣으면 두 장으로 나뉜다."""
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    video: bool = False


class SongBody(Seen):
    uuid: str | None = None
    by_hand: bool = False
    """방송반이 보관함에 있는 것을 직접 확인한 곡."""


class LyricsBody(Seen):
    text: Long
    lines: Annotated[int, Field(ge=1, le=10)] | None = None
    """한 장의 줄 수. 비워 두면 빈 줄에서만 나눈다."""


class RevisionBody(BaseModel):
    revision: int
    """화면에 보이는 판. 그사이 바뀌었으면 거절한다."""


class LinkBody(BaseModel):
    name: Short


def _text_of(text: str | None, file: UploadFile | None) -> str:
    """붙여 넣은 글이나 txt 파일의 글자."""
    found = manuscript.tidy(_decoded(file) if file else text or "")
    if not 1 <= len(found) <= captions.MAX_TEXT:
        raise BadValue(f"원고는 1자에서 {captions.MAX_TEXT:,}자까지 입력할 수 있습니다.")
    return found


def _decoded(file: UploadFile) -> str:
    data = file.file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "100KB 이하의 글 파일을 선택해 주세요.")
    try:
        found = manuscript.decode(data)
    except UnicodeDecodeError:
        raise BadValue("글 파일을 읽을 수 없습니다. txt 파일로 저장하거나 내용을 붙여 넣어 주세요.") from None
    if "\0" in found:
        raise BadValue("글 파일이 아닙니다. txt 파일로 저장하거나 내용을 붙여 넣어 주세요.")
    return found


def _show(conn: Conn, held_on: date, me: Teacher, church: Church, warning: str | None = None) -> dict[str, Any]:
    week = captions.view(conn, held_on, church.captions)
    if week is None:
        raise HTTPException(404, "이 주일의 원고가 아직 없습니다.")
    return week | {"can_edit": _edits(me), "warning": warning, "studio": studio.summary(conn)}


def _withdraw(conn: Conn, manuscript_id: int, me: Teacher) -> tuple[date, bool]:
    found = captions.withdraw(conn, manuscript_id)
    if found is None:
        raise HTTPException(404, "원고를 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    log_access(conn, me.id, "예배 원고 취소", f"{found[0]}:{manuscript_id}")
    return found


def captions_router(public_url: str) -> APIRouter:
    api = APIRouter(prefix="/api", dependencies=[module_on("captions")])

    @api.get("/sunday")
    def read_sunday(me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        captions.collect(conn, today())
        return sunday.board(conn, church, now())

    @api.get("/captions")
    def read_weeks(me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        captions.collect(conn, today())
        return {"weeks": captions.weeks(conn, church.captions, today()), "can_edit": _edits(me), "studio": studio.summary(conn)}

    @api.post("/captions/manuscripts", status_code=201)
    def add_manuscript(
        me: Editor, conn: Db, church: ChurchNow,
        text: Annotated[str | None, Form()] = None, file: UploadFile | None = None,
        held_on: Annotated[date | None, Form()] = None, kind: Annotated[Kind | None, Form()] = None,
        instead_of: Annotated[int | None, Form()] = None,
    ) -> dict[str, Any]:
        """instead_of는 종류나 날짜가 틀려서 이 글로 바꿀 원고. 새 글을 받지 못하면 그 원고도 그대로 둔다."""
        given = _text_of(text, file)
        warning = refuse_names(conn, given)
        if instead_of is not None:
            _withdraw(conn, instead_of, me)
        day = captions.receive(conn, given, kind, held_on, me.name, today())
        log_access(conn, me.id, "예배 원고 등록", day.isoformat())
        return _show(conn, day, me, church, warning)

    @api.delete("/captions/manuscripts/{manuscript_id}")
    def withdraw(manuscript_id: int, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """잘못 등록한 원고를 취소한다. 그 주일에 남은 원고가 없으면 week는 null이다."""
        held_on, left = _withdraw(conn, manuscript_id, me)
        return {"held_on": held_on, "week": _show(conn, held_on, me, church) if left else None}

    @api.get("/captions/library")
    def search_library(me: Editor, conn: Db, title: Annotated[str, StringConstraints(max_length=100)]) -> list[Row]:
        return songs.candidates(title, songs.library(conn))

    @api.get("/captions/links")
    def read_links(me: Editor, conn: Db) -> list[Row]:
        return conn.execute("select id, name, created_at from manuscript_links order by id").fetchall()

    @api.post("/captions/links", status_code=201)
    def add_link(body: LinkBody, me: Editor, conn: Db) -> dict[str, str | None]:
        """token은 이때 한 번만 보여 준다. url은 교회 밖에서 열리는 주소이며, 외부 주소가 없는 교회에서는 null이다."""
        token = captions.add_link(conn, body.name, me.id)
        log_access(conn, me.id, "원고 링크 만들기")
        return {"token": token, "url": f"{public_url}/#/manuscript/{token}" if public_url else None}

    @api.delete("/captions/links/{link_id}")
    def close_link(link_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        captions.collect(conn, today())
        if conn.execute("delete from manuscript_links where id = %s", (link_id,)).rowcount == 0:
            raise HTTPException(404, "원고 링크를 찾을 수 없습니다.")
        log_access(conn, me.id, "원고 링크 해제", str(link_id))
        return {"ok": True}

    @api.put("/captions/slides/{slide_id}")
    def edit_slide(slide_id: int, body: SlideBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        found = captions.edit_slide(conn, slide_id, body.body, body.note, body.video, body.revision)
        if found is None:
            raise HTTPException(404, "자료를 찾을 수 없습니다. 화면을 새로 열어 주세요.")
        return _show(conn, found[0], me, church, found[1])

    @api.put("/captions/songs/{song_id}")
    def link_song(song_id: int, body: SongBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return _show(conn, _known(captions.link_song(conn, song_id, body.uuid, body.by_hand, body.revision)), me, church)

    @api.put("/captions/songs/{song_id}/lyrics")
    def write_lyrics(song_id: int, body: LyricsBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        held_on, warning = captions.write_lyrics(conn, song_id, body.text, body.lines, body.revision)
        return _show(conn, _known(held_on), me, church, warning)

    @api.get("/captions/{held_on}")
    def read_week(held_on: date, me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        captions.collect(conn, today())
        return _show(conn, held_on, me, church)

    @api.put("/captions/{held_on}/checks/{key}")
    def check_off(held_on: date, key: str, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        captions.check_off(conn, held_on, key, True, me, church.captions)
        return _show(conn, held_on, me, church)

    @api.delete("/captions/{held_on}/checks/{key}")
    def undo_check(held_on: date, key: str, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        captions.check_off(conn, held_on, key, False, me, church.captions)
        return _show(conn, held_on, me, church)

    @api.post("/captions/{held_on}/confirm")
    def confirm(held_on: date, body: RevisionBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        captions.confirm(conn, held_on, body.revision, me, church.captions)
        log_access(conn, me.id, "자막 확인 완료", f"{held_on}:{body.revision}")
        return _show(conn, held_on, me, church)

    @api.post("/captions/{held_on}/send")
    def send(held_on: date, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """다시 전달하고 다시 검사한다."""
        captions.send(conn, held_on, me.id, church.captions)
        log_access(conn, me.id, "방송실로 자막 전달", held_on.isoformat())
        return _show(conn, held_on, me, church)

    @api.post("/captions/{held_on}/ready")
    def approve_by_hand(held_on: date, body: RevisionBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """방송실 화면에서 사람이 직접 비교했을 때."""
        captions.approve_by_hand(conn, held_on, body.revision, me, church.captions)
        log_access(conn, me.id, "방송 준비 직접 확인", f"{held_on}:{body.revision}")
        return _show(conn, held_on, me, church)

    @api.get("/captions/{held_on}/export")
    def export(held_on: date, me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return captions.export(conn, held_on, church.captions)

    @api.get("/captions/{held_on}/files/{number}.txt")
    def download(held_on: date, number: int, me: Viewer, conn: Db, church: ChurchNow) -> Response:
        """number는 export의 files 순서. 0부터 센다."""
        captions.confirmed(conn, held_on, church.captions)
        found = captions.files(conn, held_on)
        if not 0 <= number < len(found):
            raise HTTPException(404, "글 파일을 찾을 수 없습니다.")
        headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(found[number]['name'])}"}
        return Response(found[number]["text"].encode(), media_type="text/plain; charset=utf-8", headers=headers)

    return api


def _known(held_on: date | None) -> date:
    if held_on is None:
        raise HTTPException(404, "찬양을 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    return held_on


def manuscript_router(base: Church) -> APIRouter:
    """목사님의 원고 링크. 교회 밖에 열린 서버에서도 쓰며, 접수함에 넣기만 하고 아무것도 읽지 않는다."""
    api = APIRouter(prefix="/api")

    @api.post("/manuscript/{token}", status_code=201)
    def leave_manuscript(
        token: str, conn: Db,
        text: Annotated[str | None, Form()] = None, file: UploadFile | None = None,
        held_on: Annotated[date | None, Form()] = None, kind: Annotated[Kind | None, Form()] = None,
    ) -> dict[str, bool]:
        if "captions" not in preferences.shown(conn, base).modules:
            raise HTTPException(403, "지금은 원고를 받지 않습니다. 담당 선생님께 문의해 주세요.")
        given = _text_of(text, file)
        try:
            conn.execute(
                "insert into manuscript_inbox (token_hash, held_on, kind, text) values (%s, %s, %s, %s)",
                (auth.digest(token), held_on, kind, given),
            )
        except psycopg.errors.ForeignKeyViolation:
            raise HTTPException(404, "사용할 수 없는 링크입니다. 담당 선생님께 새 링크를 요청해 주세요.") from None
        return {"ok": True}

    return api
