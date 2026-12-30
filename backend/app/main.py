"""운영 서버.

교회 안: uvicorn --factory app.main:build
교회 밖 (보호자 앨범): uvicorn --factory app.main:build_public --port 8001
"""

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from app.api import create_app, make_services
from app.api_albums import create_public_app
from app.config import BACKEND, Settings, settings_from_env
from app.db import Conn, migrate, open_pool
from app.faces import open_engine
from app.kakao import open_kakao
from app.sources import open_event_drive, open_source
from app.zones import ALBUM_ROLE

STATIC = BACKEND.parent / "frontend" / "dist"


def _open() -> tuple[Settings, ConnectionPool[Conn]]:
    settings = settings_from_env()
    pool = open_pool(settings.database_url)
    with pool.connection() as conn:
        migrate(conn)
    return settings, pool


def build() -> FastAPI:
    settings, pool = _open()
    return create_app(
        settings,
        pool,
        open_source(settings),
        open_engine(settings),
        STATIC,
        open_event_drive(settings),
        open_kakao(settings),
    )


def build_public() -> FastAPI:
    settings, owner = _open()
    owner.close()
    pool = open_pool(settings.database_url, role=ALBUM_ROLE)
    return create_public_app(make_services(settings, None, None), pool, STATIC)
