"""운영 서버.

업무 서버: uvicorn --factory app.main:build
외부 공개 서버 (보호자 앨범, 신청 화면): uvicorn --factory app.main:build_public --port 8001
"""

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from app.api import create_app, make_services
from app.api_albums import create_public_app
from app.config import BACKEND, Settings, settings_from_env
from app.db import Conn, migrate, open_pool
from app.faces import open_engine
from app.links import LiveLinks
from app.zones import ALBUM_ROLE, ORDER_ROLE

STATIC = BACKEND.parent / "frontend" / "dist"


def _open() -> tuple[Settings, ConnectionPool[Conn]]:
    settings = settings_from_env()
    pool = open_pool(settings.database_url)
    with pool.connection() as conn:
        migrate(conn)
    return settings, pool


def build() -> FastAPI:
    settings, pool = _open()
    return create_app(settings, pool, LiveLinks(settings), open_engine(settings), STATIC)


def build_public() -> FastAPI:
    settings, owner = _open()
    owner.close()
    albums, orders = (open_pool(settings.database_url, role=role) for role in (ALBUM_ROLE, ORDER_ROLE))
    return create_public_app(make_services(settings, None, None), albums, orders, STATIC)
