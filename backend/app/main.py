"""운영 서버.

업무 서버: uvicorn --factory app.main:build
외부 공개 서버 (보호자 앨범, 신청 화면): uvicorn --factory app.main:build_public --port 8001
"""

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from app import tablet_pin
from app.api import create_app, make_services
from app.api_albums import create_public_app
from app.config import BACKEND, Settings, settings_from_env
from app.db import Conn, migrate, open_pool
from app.faces import open_engine
from app.links import LiveLinks
from app.zones import ALBUM_ROLE, APP_ROLE, ORDER_ROLE

STATIC = BACKEND.parent / "frontend" / "dist"


def prepare(settings: Settings) -> None:
    """표와 권한을 최신으로 맞춘다. 서버는 이 연결을 쓰지 않고, 할 일에 맞게 권한을 낮춘 역할로 다시 연결한다."""
    with open_pool(settings.database_url) as pool, pool.connection() as conn:
        migrate(conn)
        tablet_pin.start_with(conn, settings.tablet_pin)


def _pools(settings: Settings, roles: dict[str, str]) -> list[ConnectionPool[Conn]]:
    """주소와 역할의 짝마다 하나의 연결. 준비를 마친 서버에는 권한이 낮은 계정의 주소만 있어 그대로 연결한다."""
    if settings.database_ready:
        return [open_pool(url) for url in roles]
    prepare(settings)
    return [open_pool(settings.database_url, role, settings.face_key) for role in roles.values()]


def build() -> FastAPI:
    settings = settings_from_env()
    [pool] = _pools(settings, {settings.database_url: APP_ROLE})
    return create_app(settings, pool, LiveLinks(settings), open_engine(settings), STATIC)


def build_public() -> FastAPI:
    settings = settings_from_env()
    albums, orders = _pools(settings, {settings.database_url: ALBUM_ROLE, settings.orders_url: ORDER_ROLE})
    return create_public_app(make_services(settings, None, None), albums, orders, STATIC)
