"""구글 드라이브 열람. 구글에 로그인하지 않은 선생님도 앱 안에서 폴더와 파일을 본다."""

import time
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from app import documents
from app.auth import Teacher
from app.db import Conn, log_view
from app.deps import Db, Me, module_on
from app.documents import PDF, XLSX, NotShared, Shelf, view_of
from app.forms import Refused
from app.links import Links
from app.privacy import NameCheck, name_check
from app.sources import DocumentSource, Entry

Id = Annotated[str, Query(min_length=1, max_length=500)]
RECENT = 30
MAX_FOUND = 100
WATCH_S = 300
ENDINGS = {PDF: ".pdf", XLSX: ".xlsx"}
SAFE = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
}
VIEW_POLICY = "script-src 'none'; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'"
"""앱 안에 끼워 보여 주는 PDF와 사진. sandbox를 쓰면 크롬이 PDF를 열지 않으므로 스크립트만 막는다."""


def event_drive(links: Links, conn: Conn) -> DocumentSource:
    drive = links.events(conn)
    if drive is None:
        raise HTTPException(503, "행사 문서용 구글 드라이브가 아직 연결되지 않았습니다.")
    return drive


def show_file(entry: Entry, names: NameCheck, folder: str | None = None) -> dict[str, Any]:
    return {
        "id": entry.id,
        "name": entry.name,
        "link": entry.link,
        "view": view_of(entry),
        "mime": entry.mime,
        "modified_at": entry.modified_at,
        "editor": entry.editor,
        "size": entry.size,
        "folder": folder,
        "has_student_name": bool(names.find(entry.name).sure),
    }


def _headers(name: str, show: bool) -> dict[str, str]:
    policy = VIEW_POLICY if show else "default-src 'none'; sandbox"
    where = "inline" if show else "attachment"
    return {**SAFE, "Content-Security-Policy": policy, "Content-Disposition": f"{where}; filename*=UTF-8''{quote(name, safe='')}"}


def _send(data: bytes, mime: str, name: str, show: bool) -> Response:
    return Response(data, media_type=mime if show or mime in ENDINGS else "application/octet-stream", headers=_headers(name, show))


def _whole(source: DocumentSource, entry: Entry, show: bool) -> Response:
    size = entry.size or 0
    headers = {**_headers(entry.name, show), "Content-Length": str(size), "Accept-Ranges": "bytes"}
    return StreamingResponse(documents.parts(source, entry, size), media_type=_playable(entry.mime) if show else "application/octet-stream", headers=headers)


def _playable(mime: str) -> str:
    """아이폰의 MOV는 담는 방식이 MP4와 같다. MOV라고 알리면 재생을 거절하는 브라우저가 있어 MP4로 알린다."""
    return "video/mp4" if mime in ("video/quicktime", "video/x-m4v") else mime


def drive_router(data_dir: Path, links: Links) -> APIRouter:
    api = APIRouter(prefix="/api/drive", dependencies=[module_on("drive")])
    shelf = Shelf(data_dir / "drive")

    def found(conn: Conn, entry_id: str) -> tuple[DocumentSource, Entry]:
        source = event_drive(links, conn)
        try:
            return source, documents.find(source, entry_id)
        except NotShared:
            raise HTTPException(404, "연결한 폴더에서 파일을 찾을 수 없습니다.") from None

    watching: dict[tuple[int, str], tuple[float, DocumentSource, Entry]] = {}

    def watched(conn: Conn, me: Teacher, entry_id: str) -> tuple[DocumentSource, Entry]:
        """동영상 하나를 보는 동안 수십 번 나누어 요청한다. 구글에 파일을 다시 묻고 기록하는 일은 몇 분에 한 번만 한다."""
        now = time.monotonic()
        for key in [key for key, (at, _, _) in list(watching.items()) if at < now - WATCH_S]:
            watching.pop(key, None)
        if (me.id, entry_id) not in watching:
            watching[me.id, entry_id] = (now, *opened(conn, me, entry_id, "재생"))
        return watching[me.id, entry_id][1:]

    def opened(conn: Conn, me: Teacher, entry_id: str, what: str = "열람") -> tuple[DocumentSource, Entry]:
        """내용을 여는 주소에서 쓴다. 파일 안에 아이의 정보가 있을 수 있으므로 누가 열었는지 남긴다."""
        source, entry = found(conn, entry_id)
        log_view(conn, me.id, f"드라이브 파일 {what}", [], entry_id)
        return source, entry

    @api.get("/folder")
    def read_folder(me: Me, conn: Db, id: Annotated[str, Query(max_length=500)] = "") -> dict[str, Any]:
        """id가 없으면 연결한 폴더."""
        source = event_drive(links, conn)
        try:
            path = documents.trail(source, id or source.root_id)
        except NotShared:
            path = None
        if path is None or (path and not path[-1].is_folder):
            raise HTTPException(404, "연결한 폴더에서 폴더를 찾을 수 없습니다.")
        names = name_check(conn)
        inside = sorted(source.children([path[-1].id if path else source.root_id]), key=lambda entry: entry.name)
        return {
            "path": [{"id": entry.id, "name": entry.name} for entry in path],
            "folders": [{"id": entry.id, "name": entry.name} for entry in inside if entry.is_folder],
            "files": [show_file(entry, names) for entry in inside if not entry.is_folder],
        }

    @api.get("/recent")
    def read_recent(me: Me, conn: Db) -> list[dict[str, Any]]:
        names = name_check(conn)
        newest = documents.newest(list(documents.walk(event_drive(links, conn))))
        return [show_file(entry, names, folder) for entry, folder in newest[:RECENT]]

    @api.get("/search")
    def search(q: Annotated[str, Query(min_length=1, max_length=100)], me: Me, conn: Db) -> list[dict[str, Any]]:
        names = name_check(conn)
        return [show_file(entry, names, folder) for entry, folder in documents.search(event_drive(links, conn), q)[:MAX_FOUND]]

    @api.get("/file")
    def read_file(id: Id, me: Me, conn: Db) -> dict[str, Any]:
        return show_file(found(conn, id)[1], name_check(conn))

    @api.get("/file/table")
    def read_table(id: Id, me: Me, conn: Db) -> dict[str, Any]:
        source, entry = opened(conn, me, id)
        if view_of(entry) != "table":
            raise Refused("표가 있는 파일만 이 방법으로 열 수 있습니다.")
        return {"sheets": documents.tables(documents.read(source, shelf, entry)[0])}

    @api.get("/file/view")
    def view(id: Id, me: Me, conn: Db) -> Response:
        source, entry = opened(conn, me, id)
        if view_of(entry) not in ("pdf", "image"):
            raise Refused("앱 안에서 바로 보여 줄 수 없는 파일입니다. 내려받아 열어 주세요.")
        data, mime = documents.read(source, shelf, entry)
        if view_of(entry) == "image":
            data, mime = documents.picture(data, mime)
        elif b"%PDF-" not in data[:1024]:
            raise Refused("PDF 파일을 열 수 없습니다. 내려받아 확인해 주세요.")
        return _send(data, mime, entry.name, show=True)

    @api.get("/file/video")
    def play(id: Id, me: Me, conn: Db, range: Annotated[str | None, Header(max_length=100)] = None) -> Response:
        """화면이 보는 만큼씩 이어서 받는다. 앞으로 건너뛰어도 그 자리부터 재생된다."""
        source, entry = watched(conn, me, id)
        if view_of(entry) != "video" or not entry.size:
            raise Refused("재생할 수 있는 동영상이 아닙니다.")
        try:
            piece = documents.stretch(range, entry.size)
        except ValueError:
            return Response(status_code=416, headers={**SAFE, "Content-Range": f"bytes */{entry.size}"})
        if piece is None:
            return _whole(source, entry, show=True)
        start, end = piece
        headers = {**_headers(entry.name, True), "Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{entry.size}"}
        return Response(source.part(entry.id, start, end), 206, headers, _playable(entry.mime))

    @api.get("/file/download")
    def download(id: Id, me: Me, conn: Db) -> Response:
        source, entry = opened(conn, me, id, "내려받기")
        if view_of(entry) == "video" and entry.size:
            return _whole(source, entry, show=False)
        data, mime = documents.read(source, shelf, entry)
        ending = ENDINGS.get(mime, "")
        name = entry.name if entry.name.lower().endswith(ending) else entry.name + ending
        return _send(data, mime, name, show=False)

    return api
