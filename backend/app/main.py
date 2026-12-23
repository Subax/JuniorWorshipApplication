"""운영 서버: uvicorn --factory app.main:build"""

from fastapi import FastAPI

from app.api import create_app
from app.config import BACKEND, settings_from_env
from app.db import migrate, open_pool
from app.faces import open_engine
from app.sources import open_source


def build() -> FastAPI:
    settings = settings_from_env()
    pool = open_pool(settings.database_url)
    with pool.connection() as conn:
        migrate(conn)
    static_dir = BACKEND.parent / "frontend" / "dist"
    return create_app(settings, pool, open_source(settings), open_engine(settings), static_dir)
