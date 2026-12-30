import io
import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image
from psycopg_pool import ConnectionPool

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
from app.zones import ALBUM_ROLE, ORDER_ROLE
from demo.faces import HAIR, DemoEngine, draw_person

DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://jw:jw@localhost/jw_test")
PASSWORD = "virtual-password"
TODAY = date(2026, 12, 23)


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

    def export(self, entry_id: str, mime: str) -> bytes:
        return self.download(entry_id)


@dataclass
class FakeLinks:
    """외부에 연결하지 않는 가짜 연결."""

    drive: FakeDrive
    event_drive: FakeDocuments
    kakao_app: Kakao | None = None
    ai_model: Model | None = None

    def photos(self, conn: Conn) -> FakeDrive:
        return self.drive

    def events(self, conn: Conn) -> FakeDocuments:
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
    drive: FakeDrive
    engine: DemoEngine
    events: FakeDocuments
    album_pool: ConnectionPool[Conn]
    order_pool: ConnectionPool[Conn]
    ai_model: Model | None = None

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
        app = create_app(self.settings, self.pool, FakeLinks(self.drive, self.events, kakao, self.ai_model), self.engine)
        return TestClient(app)

    def guardian(self) -> TestClient:
        """운영과 같이 권한을 낮춘 데이터베이스 연결을 쓴다."""
        return TestClient(create_public_app(make_services(self.settings, None, None), self.album_pool, self.order_pool))


@pytest.fixture(scope="session")
def pool() -> Iterator[ConnectionPool[Conn]]:
    with open_pool(DATABASE_URL) as pool:
        with pool.connection() as conn:
            conn.execute("drop schema if exists face, personal, intake cascade")
            conn.execute("drop schema public cascade")
            conn.execute("create schema public")
            migrate(conn)
        yield pool


@pytest.fixture(scope="session")
def album_pool(pool: ConnectionPool[Conn]) -> Iterator[ConnectionPool[Conn]]:
    with open_pool(DATABASE_URL, role=ALBUM_ROLE) as album_pool:
        yield album_pool


@pytest.fixture(scope="session")
def order_pool(pool: ConnectionPool[Conn]) -> Iterator[ConnectionPool[Conn]]:
    with open_pool(DATABASE_URL, role=ORDER_ROLE) as order_pool:
        yield order_pool


@pytest.fixture
def world(
    pool: ConnectionPool[Conn], album_pool: ConnectionPool[Conn], order_pool: ConnectionPool[Conn], tmp_path: Path
) -> World:
    with pool.connection() as conn:
        conn.execute(
            """update backup_status set finished_at = null, error = null;
               truncate wiki_checks, sound_channels, sound_scenes, offers, bank_phones, personal.deposits, intake.orders, intake.order_changes, intake.bank_links, intake.bank_alerts, worship_weeks, manuscript_links, studios, studio_library, discussions, kakao_trips, teachers, sessions, login_failures, access_log, students, photo_consents, face.templates, classes, device_codes, personal.child_revisions,
               albums, events, event_tasks, church_settings, setting_changes, church_pictures, connection_keys, teacher_roles, child_fields, todos, duties, manittos, alerts, face_login_consents, newcomers, welcome_weeks, attitudes, awards, attendance, talent_batches, talent_entries, activities, uploaders, photos, photo_people, drive_issues restart identity cascade"""
        )
    settings = Settings(
        database_url=DATABASE_URL,
        data_dir=tmp_path,
        face_key=Fernet.generate_key().decode(),
        church=load_church(BACKEND / "church.toml"),
        secure_cookies=False,
    )
    return World(settings, pool, FakeDrive(), DemoEngine(), FakeDocuments(), album_pool, order_pool)


def enroll(client: TestClient, name: str, grade: int, hair: int) -> int:
    student = client.post("/api/students", json={"name": name, "grade": grade, "consent_signed_on": "2026-12-01"}).json()["id"]
    assert client.put(f"/api/students/{student}/consents/photo", json={"signed_on": "2026-12-01"}).status_code == 200
    face = client.post(f"/api/students/{student}/face", files={"photo": ("face.jpg", picture(hair), "image/jpeg")})
    assert face.status_code == 200, face.text
    return int(student)


