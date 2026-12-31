import hashlib
import io
import os
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from psycopg_pool import ConnectionPool

from app import auth
from app.ai import Model
from app.api import create_app, make_services
from app.api_albums import create_public_app
from app.auth import Role, add_teacher
from app.config import BACKEND, Settings, load_church
from app.db import Conn, migrate, open_pool
from app.faces import EmbeddingCipher
from app.images import PhotoStore
from app.kakao import Kakao
from app.sources import FOLDER_TYPE, KST, Entry, Listing, RemoteFolder, RemoteOther, RemotePhoto, SourceError
from app.sync import PhotoSync
from app.zones import ALBUM_ROLE, APP_ROLE, ORDER_ROLE
from demo.faces import HAIR, DemoEngine, draw_person
from face_help import register

DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://jw:jw@localhost/jw_test")
DATABASE_KEY = "가상 열쇠"
"""서버의 데이터베이스 계정에 쓰는 시험용 열쇠."""
PASSWORD = "virtual-password"
TODAY = date(2026, 12, 23)

STRONG_SCRYPT = auth._scrypt
"""운영에서 쓰는 비밀번호 해시. 한 번에 약 0.1초가 걸리므로 시험에서만 가벼운 것으로 바꾼다."""
auth._scrypt = lambda password, salt: hashlib.scrypt(password.encode(), salt=salt, n=2, r=8, p=1)


def picture(*people: int, exif: Image.Exif | None = None, scale: float = 1) -> bytes:
    """HAIR 번호의 가상 인물이 나란히 선 사진. scale이 작으면 멀리 서 있다."""
    canvas = Image.new("RGB", (1200, 800), (190, 230, 190))
    for slot, person in enumerate(people):
        draw_person(canvas, (200 + slot * 260, 300), int(100 * scale), HAIR[person])
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=92, exif=exif or Image.Exif())
    return out.getvalue()


@dataclass
class FakeDrive:
    """메모리 안의 드라이브. offline이면 모든 요청이 실패한다."""

    folders: dict[str, dict[str, tuple[RemotePhoto | RemoteOther, bytes]]] = field(default_factory=dict)
    loose: list[RemotePhoto] = field(default_factory=list)
    broken_folder: str | None = None
    offline: bool = False

    def put(self, folder: str, photo_id: str, data: bytes, teacher: str = "김교사", email: str | None = None) -> None:
        photo = RemotePhoto(photo_id, f"{photo_id}.jpg", None, teacher, email, datetime(2026, 12, 23, 12, tzinfo=KST), None)
        self.folders.setdefault(folder, {})[photo_id] = (photo, data)

    def put_file(self, folder: str, name: str) -> None:
        self.folders.setdefault(folder, {})[name] = (RemoteOther(name, name, None), b"")

    def list_folder(self, folder_id: str | None) -> Listing:
        if self.offline or (folder_id is not None and folder_id == self.broken_folder):
            raise SourceError("드라이브 연결 실패")
        if folder_id is None:
            return Listing([RemoteFolder(n, n, f"https://drive.test/{n}") for n in self.folders], list(self.loose))
        files = [file for file, _ in self.folders[folder_id].values()]
        return Listing(
            photos=[f for f in files if isinstance(f, RemotePhoto)], others=[f for f in files if isinstance(f, RemoteOther)]
        )

    def create_folder(self, name: str) -> RemoteFolder:
        assert name not in self.folders
        self.folders[name] = {}
        return RemoteFolder(name, name, f"https://drive.test/{name}")

    def download(self, photo_id: str) -> bytes:
        if self.offline:
            raise SourceError("드라이브 연결 실패")
        return next(files[photo_id][1] for files in self.folders.values() if photo_id in files)


@dataclass
class FakeDocuments:
    """행사 문서 폴더."""

    root_id: str = "root"
    entries: dict[str, tuple[Entry, bytes]] = field(default_factory=dict)
    loads: list[str] = field(default_factory=list)

    @property
    def folders(self) -> list[str]:
        return [entry.name for entry, _ in self.entries.values() if entry.is_folder]

    def put_file(
        self, folder: str, name: str, mime: str = "application/vnd.google-apps.document", data: bytes = b"%PDF-1.4",
        modified: datetime = datetime(2026, 12, 23, 12, tzinfo=KST), size: int | None = None,
    ) -> None:
        self.entries[name] = (Entry(name, name, mime, folder, f"https://docs.test/{name}", modified, "김가상", size), data)

    def entry(self, entry_id: str) -> Entry | None:
        return self.entries[entry_id][0] if entry_id in self.entries else None

    def children(self, folder_ids: list[str]) -> list[Entry]:
        return [entry for entry, _ in self.entries.values() if entry.parent in folder_ids]

    def create_folder(self, name: str) -> RemoteFolder:
        assert name not in self.entries
        self.put_file(self.root_id, name, FOLDER_TYPE)
        return RemoteFolder(name, name, f"https://drive.test/{name}")

    def download(self, photo_id: str) -> bytes:
        self.loads.append(photo_id)
        return self.entries[photo_id][1]

    def part(self, entry_id: str, start: int, end: int) -> bytes:
        self.loads.append(f"{entry_id} {start}-{end}")
        return self.entries[entry_id][1][start : end + 1]

    def export(self, entry_id: str, mime: str) -> bytes:
        return self.download(entry_id)


@dataclass
class FakeLinks:
    """외부에 연결하지 않는 가짜 연결."""

    drive: FakeDrive
    event_drive: FakeDocuments | None
    kakao_app: Kakao | None = None
    ai_model: Model | None = None

    def photos(self, conn: Conn) -> FakeDrive:
        return self.drive

    def events(self, conn: Conn) -> FakeDocuments | None:
        return self.event_drive

    def kakao(self, conn: Conn) -> Kakao | None:
        return self.kakao_app

    def ai(self, conn: Conn) -> Model | None:
        return self.ai_model

    def check(self, conn: Conn, service: str) -> None:
        pass


@dataclass
class World:
    settings: Settings
    pool: ConnectionPool[Conn]
    """시험이 저장된 값을 직접 확인하는 소유자의 연결. 앱은 app_pool로만 접속한다."""
    drive: FakeDrive
    engine: DemoEngine
    events: FakeDocuments
    album_pool: ConnectionPool[Conn]
    order_pool: ConnectionPool[Conn]
    app_pool: ConnectionPool[Conn]
    ai_model: Model | None = None
    apps: "Apps | None" = None
    homes: int = 0

    def sync(self, today: date = TODAY) -> None:
        church = self.settings.church
        PhotoSync(
            self.pool,
            lambda _: self.drive,
            self.engine,
            PhotoStore(self.settings.data_dir, church.view_px, church.thumb_px),
            EmbeddingCipher(self.settings.face_key),
            church,
        ).run_once(today)

    def client(self, login_id: str = "admin", role: Role = "admin", google_email: str | None = None) -> TestClient:
        with self.pool.connection() as conn:
            known = conn.execute("select 1 from teachers where login_id = %s", (login_id,)).fetchone()
            if known is None:
                add_teacher(conn, login_id, f"{login_id} 선생님", PASSWORD, role, google_email)
        client = self.visitor()
        assert client.post("/api/login", json={"login_id": login_id, "password": PASSWORD}).status_code == 200
        return client

    def visitor(self, kakao: Kakao | None = None) -> TestClient:
        links = FakeLinks(self.drive, self.events, kakao, self.ai_model)
        assert self.apps is not None
        return TestClient(self.apps.open(self.settings, self.app_pool, links, self.engine))

    def guardian(self, address: str | None = None) -> TestClient:
        """운영과 같이 권한을 낮춘 데이터베이스 연결을 쓴다. 주소를 주지 않으면 매번 다른 집에서 접속한 것으로 본다."""
        self.homes += 1
        app = create_public_app(make_services(self.settings, None, None), self.album_pool, self.order_pool)
        return TestClient(app, client=(address or f"10.0.{self.homes // 250 + 1}.{self.homes % 250}", 50000))


class Apps:
    """앱은 상태를 갖지 않고 만드는 데 0.5초가 걸리므로, 설정이 같으면 같은 앱을 다시 쓴다. 가짜 연결만 바꿔 준다."""

    def __init__(self) -> None:
        self._kept: list[tuple[Settings, FastAPI, FakeLinks]] = []

    def open(self, settings: Settings, pool: ConnectionPool[Conn], links: FakeLinks, engine: DemoEngine) -> FastAPI:
        if links.kakao_app is not None:
            return create_app(settings, pool, links, engine)
        for known, app, kept in self._kept:
            if known == settings:
                vars(kept).update(vars(links))
                return app
        app = create_app(settings, pool, links, engine)
        self._kept = [*self._kept[-3:], (settings, app, links)]
        return app


def _cleaner(conn: Conn) -> Callable[[Conn], None]:
    """시험이 남긴 자료와 번호를 지우는 함수. 쓴 표만 비우므로 표가 많아져도 느려지지 않는다."""
    names = [
        row["name"]
        for row in conn.execute(
            """select format('%I.%I', schemaname, tablename) as name from pg_tables
               where schemaname in ('public', 'personal', 'face', 'intake', 'audit')"""
        ).fetchall()
    ]
    # 마이그레이션이 처음부터 넣어 둔 행이 있는 표는 비우지 않는다.
    names = [name for name in names if conn.execute(f"select 1 from {name} limit 1").fetchone() is None]  # type: ignore[arg-type]
    used = " union all ".join(f"select '{name}' as name where exists (select from {name})" for name in names)

    def clean(conn: Conn) -> None:
        conn.execute("update backup_status set finished_at = null, error = null")
        # 쓴 표를 모두 비우므로 표 사이의 연결은 확인하지 않아도 된다. truncate는 연결된 표를 모두 새로 만들어 20배 느리다.
        conn.execute("set local session_replication_role = replica")
        for row in conn.execute(used).fetchall():  # type: ignore[arg-type]
            conn.execute(f"delete from {row['name']}")  # type: ignore[arg-type]
        conn.execute(
            """select setval(format('%I.%I', schemaname, sequencename)::regclass, start_value, false)
               from pg_sequences where last_value is not null"""
        )

    return clean


@pytest.fixture(scope="session")
def apps() -> Apps:
    return Apps()


@pytest.fixture(scope="session")
def clean(pool: ConnectionPool[Conn]) -> Callable[[Conn], None]:
    with pool.connection() as conn:
        return _cleaner(conn)


@pytest.fixture(scope="session")
def base_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    return Settings(
        database_url=DATABASE_URL,
        data_dir=tmp_path_factory.mktemp("data"),
        face_key=Fernet.generate_key().decode(),
        church=load_church(BACKEND / "church.toml"),
        secure_cookies=False,
    )


@pytest.fixture(scope="session")
def pool() -> Iterator[ConnectionPool[Conn]]:
    with open_pool(DATABASE_URL) as pool:
        with pool.connection() as conn:
            conn.execute("drop schema if exists face, personal, intake, audit cascade")
            conn.execute("drop schema public cascade")
            conn.execute("create schema public")
            migrate(conn)
        yield pool


@pytest.fixture(scope="session")
def album_pool(pool: ConnectionPool[Conn]) -> Iterator[ConnectionPool[Conn]]:
    with open_pool(DATABASE_URL, role=ALBUM_ROLE, key=DATABASE_KEY) as album_pool:
        yield album_pool


@pytest.fixture(scope="session")
def order_pool(pool: ConnectionPool[Conn]) -> Iterator[ConnectionPool[Conn]]:
    with open_pool(DATABASE_URL, role=ORDER_ROLE, key=DATABASE_KEY) as order_pool:
        yield order_pool


@pytest.fixture(scope="session")
def app_pool(pool: ConnectionPool[Conn]) -> Iterator[ConnectionPool[Conn]]:
    with open_pool(DATABASE_URL, role=APP_ROLE, key=DATABASE_KEY) as app_pool:
        yield app_pool


@pytest.fixture
def world(
    pool: ConnectionPool[Conn], album_pool: ConnectionPool[Conn], order_pool: ConnectionPool[Conn], app_pool: ConnectionPool[Conn],
    clean: Callable[[Conn], None], base_settings: Settings, apps: Apps,
) -> World:
    with pool.connection() as conn:
        clean(conn)
    shutil.rmtree(base_settings.data_dir)
    base_settings.data_dir.mkdir()
    return World(base_settings, pool, FakeDrive(), DemoEngine(), FakeDocuments(), album_pool, order_pool, app_pool, apps=apps)


def enroll(client: TestClient, name: str, grade: int, hair: int) -> int:
    student = client.post("/api/students", json={"name": name, "grade": grade, "consent_signed_on": "2026-12-01"}).json()["id"]
    assert client.put(f"/api/students/{student}/consents/photo", json={"signed_on": "2026-12-01"}).status_code == 200
    register(client, student, hair)
    return int(student)


