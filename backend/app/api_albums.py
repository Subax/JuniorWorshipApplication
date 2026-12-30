from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Cookie, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, StringConstraints
from starlette.middleware.base import RequestResponseEndpoint

from app import albums, church_info, preferences
from app.api_captions import manuscript_router
from app.api_children import bad_value
from app.api_intake import intake_router
from app.db import Conn, Row, log_access
from app.deps import Db, Me, Services
from app.forms import BadValue, Refused
from app.images import Size

COOKIE = "jw_album"
MAX_PUBLIC_BODY = 500_000
PRIVATE = {"Cache-Control": "private, no-store"}


class AlbumBody(BaseModel):
    photo_ids: list[int]


class PinBody(BaseModel):
    pin: Annotated[str, StringConstraints(pattern=r"^\d{4}$")]


def album_router(services: Services) -> APIRouter:
    """교사가 사진을 고르고 링크를 만드는 화면."""
    store = services.store
    api = APIRouter(prefix="/api")

    @api.get("/students/{student_id}/album")
    def read_choices(student_id: int, me: Me, conn: Db) -> dict[str, Any]:
        log_access(conn, me.id, "앨범 준비", str(student_id))
        student = conn.execute("select name from students where id = %s", (student_id,)).fetchone()
        if student is None:
            raise HTTPException(404, "학생을 찾을 수 없습니다.")
        return {
            "name": student["name"],
            "photos": albums.shareable(conn, student_id),
            "albums": albums.current(conn, student_id),
            "public_url": services.settings.public_url,
        }

    @api.get("/students/{student_id}/album/{photo_id}.jpg")
    def preview(student_id: int, photo_id: int, me: Me, conn: Db) -> Response:
        if photo_id not in {row["id"] for row in albums.shareable(conn, student_id)}:
            raise HTTPException(404, "사진을 찾을 수 없습니다.")
        body = albums.render(store, photo_id, albums.faces_to_hide(conn, photo_id), albums.SHARE_PX["thumb"])
        return Response(body, media_type="image/jpeg", headers=PRIVATE)

    @api.post("/students/{student_id}/album", status_code=201)
    def create(student_id: int, body: AlbumBody, me: Me, conn: Db) -> dict[str, Any]:
        made = albums.create(conn, student_id, body.photo_ids, me.id)
        log_access(conn, me.id, "앨범 공유", f"{student_id}:{made['id']}")
        return made

    @api.delete("/albums/{album_id}")
    def close(album_id: int, me: Me, conn: Db) -> dict[str, bool]:
        conn.execute("delete from albums where id = %s", (album_id,))
        log_access(conn, me.id, "앨범 닫기", str(album_id))
        return {"ok": True}

    return api


def guardian_router(services: Services, public: bool = False) -> APIRouter:
    """보호자용 화면. 교회 밖에 공개되는 주소이므로 명단이나 교사 기능을 추가하지 않는다.

    신청 화면의 주소는 api_intake.py에 따로 있다. public이면 배경 사진을 내보내지 않고 로고만 보여 준다.
    """
    api = APIRouter(prefix="/api")

    @api.get("/church")
    def read_church(conn: Db) -> dict[str, Any]:
        kakao_login = services.links is not None and services.links.kakao(conn) is not None
        found = church_info.read(conn, services.settings.church, services.engine is not None, kakao_login)
        return found | {"backgrounds": dict.fromkeys(found["backgrounds"])} if public else found

    @api.get("/church/pictures/{picture_id}")
    def read_picture(picture_id: str, conn: Db) -> Response:
        """로고와 배경 사진. 로그인 화면에도 나오므로 누구나 볼 수 있다."""
        found = church_info.picture(conn, picture_id)
        if found is None or (public and picture_id != preferences.shown(conn, services.settings.church).logo):
            raise HTTPException(404, "사진을 찾을 수 없습니다.")
        headers = {"Cache-Control": "public, max-age=31536000, immutable"}
        return Response(found["body"], media_type=found["media_type"], headers=headers)

    @api.post("/album/{token}/open")
    def unlock(token: str, body: PinBody, response: Response, conn: Db) -> dict[str, bool]:
        session = albums.unlock(conn, token, body.pin)
        if session is None:
            conn.commit()
            raise HTTPException(401, "비밀번호가 맞지 않습니다.")
        response.set_cookie(
            COOKIE,
            session,
            max_age=int(albums.SESSION.total_seconds()),
            path="/api/album",
            httponly=True,
            samesite="strict",
            secure=services.settings.secure_cookies,
        )
        return {"ok": True}

    @api.get("/album")
    def read_album(conn: Db, jw_album: Annotated[str | None, Cookie()] = None) -> dict[str, str | datetime | list[Row]]:
        album = albums.opened(conn, jw_album)
        log_access(conn, None, "보호자 앨범 열람", str(album["id"]))
        return {"name": album["name"], "expires_at": album["expires_at"], "photos": albums.photos(conn, album)}

    @api.get("/album/photos/{photo_id}/{size}.jpg")
    def read_photo(
        photo_id: int, size: Size, conn: Db, jw_album: Annotated[str | None, Cookie()] = None
    ) -> Response:
        album = albums.opened(conn, jw_album)
        if photo_id not in {row["id"] for row in albums.photos(conn, album)}:
            raise HTTPException(404, "사진을 찾을 수 없습니다.")
        body = albums.render(services.store, photo_id, albums.faces_to_hide(conn, photo_id), albums.SHARE_PX[size])
        return Response(body, media_type="image/jpeg", headers=PRIVATE)

    return api


def album_closed(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse({"detail": "만료되었거나 닫힌 앨범입니다. 담당 선생님께 새 링크를 요청해 주세요."}, 410)


def create_public_app(
    services: Services, pool: ConnectionPool[Conn], order_pool: ConnectionPool[Conn], static_dir: Path | None = None
) -> FastAPI:
    """교회 밖에 여는 서버. 명단과 교사 기능이 아예 들어 있지 않다. pool은 앨범, order_pool은 신청 화면의 역할로 연 연결이다."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.pool = pool
    app.add_exception_handler(albums.AlbumClosed, album_closed)

    @app.exception_handler(Refused)
    def refused(_: Request, error: Refused) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(RequestValidationError)
    def invalid(_: Request, __: RequestValidationError) -> JSONResponse:
        """기본 응답에는 입력한 값이 들어간다. 이름과 알림 원문이 되돌아가거나 남지 않게 한다."""
        return JSONResponse({"detail": "입력한 내용을 다시 확인해 주세요."}, 422)

    app.add_exception_handler(BadValue, bad_value)

    @app.middleware("http")
    async def refuse_large(request: Request, call_next: RequestResponseEndpoint) -> Response:
        """본문을 받기 전에 크기를 확인한다. 이 서버로 큰 파일을 보낼 일은 없다."""
        size = request.headers.get("content-length", "0")
        if "transfer-encoding" in request.headers or not size.isdecimal() or int(size) > MAX_PUBLIC_BODY:
            return JSONResponse({"detail": "보내는 자료가 너무 큽니다."}, 413)
        return await call_next(request)

    app.include_router(guardian_router(services, public=True))
    app.include_router(intake_router(services, order_pool))
    app.include_router(manuscript_router(services.settings.church))
    if static_dir is not None and static_dir.exists():
        app.mount("/", StaticFiles(directory=static_dir, html=True))
    return app
