"""운영 서버.

업무 서버: uvicorn --factory app.main:build
외부 공개 서버 (보호자 앨범, 신청 화면): uvicorn --factory app.main:build_public --port 8001
"""

from fastapi import FastAPI

from app import tablet_pin
from app.api import create_app, make_services
from app.api_albums import create_public_app
from app.config import BACKEND, Settings, settings_from_env
from app.db import migrate, open_pool
from app.faces import open_engine
from app.links import LiveLinks
from app.zones import ALBUM_ROLE, APP_ROLE, ORDER_ROLE

STATIC = BACKEND.parent / "frontend" / "dist"


def _prepare() -> Settings:
    """표와 권한을 최신으로 맞춘다. 서버는 이 연결을 쓰지 않고, 할 일에 맞게 권한을 낮춘 역할로 다시 연결한다."""
    settings = settings_from_env()
    with open_pool(settings.database_url) as pool, pool.connection() as conn:
        migrate(conn)
        tablet_pin.start_with(conn, settings.tablet_pin)
    return settings


def build() -> FastAPI:
    settings = _prepare()
    return create_app(settings, open_pool(settings.database_url, APP_ROLE, settings.face_key), LiveLinks(settings), open_engine(settings), STATIC)


def build_public() -> FastAPI:
    settings = _prepare()
    albums, orders = (open_pool(settings.database_url, role, settings.face_key) for role in (ALBUM_ROLE, ORDER_ROLE))
    return create_public_app(make_services(settings, None, None), albums, orders, STATIC)
