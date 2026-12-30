import os
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from cryptography.fernet import Fernet
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

from app import backup, db
from app.backup import BackupFailed
from app.config import Settings
from app.sources import KST
from conftest import DATABASE_URL, World, enroll, picture

NIGHT = datetime(2026, 12, 23, 3, 5, tzinfo=KST)


@pytest.fixture
def disk(world: World, tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("ssd")
    world.settings = replace(world.settings, backup_dir=root)
    return root


@pytest.fixture
def empty(tmp_path_factory: pytest.TempPathFactory, world: World):
    """다른 맥에서 새로 시작하는 상황: 빈 데이터베이스와 빈 폴더."""
    name = f"{conninfo_to_dict(DATABASE_URL)['dbname']}_restored"
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        conn.execute(sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(name)))
        conn.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
        yield replace(
            world.settings, database_url=make_conninfo(DATABASE_URL, dbname=name), data_dir=tmp_path_factory.mktemp("new")
        )
        conn.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(name)))


def with_photo(world: World) -> None:
    enroll(world.client(), "하늘", 3, hair=0)
    world.drive.put("261220", "a", picture(0))
    world.sync()


def rows(settings: Settings, query: str) -> list:
    with psycopg.connect(settings.database_url) as conn:
        return conn.execute(query).fetchall()  # type: ignore[arg-type]


def test_restore_brings_everything_back(world: World, disk: Path, empty: Settings) -> None:
    with_photo(world)
    made = backup.run(world.settings, NIGHT)
    assert backup.restore(empty, made) == 0
    for query in ("select name from students", "select status from photo_people", "select embedding from face.templates"):
        assert rows(empty, query) == rows(world.settings, query) != []
    photo = Path("photos/view/1.jpg")
    assert (empty.data_dir / photo).read_bytes() == (world.settings.data_dir / photo).read_bytes()


def test_backup_from_before_the_workware_version_restores(
    world: World, disk: Path, empty: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    old = tmp_path / "old"
    old.mkdir()
    for path in db.MIGRATIONS.glob("00[1-6]_*.sql"):
        (old / path.name).write_bytes(path.read_bytes())
    with monkeypatch.context() as patch, psycopg.connect(empty.database_url, row_factory=dict_row) as conn:
        patch.setattr(db, "MIGRATIONS", old)
        patch.setattr(db.zones, "apply", lambda conn: None)
        db.migrate(conn)
        conn.execute("insert into students (name, first_grade_year, consent_signed_on) values ('하늘', 2024, '2026-12-01')")
        conn.execute("insert into photo_consents select id, '2026-12-01' from students")
        conn.execute(
            "insert into face_templates (student_id, model, embedding, expires_on) select id, 'm', 'x', '2027-12-01' from students"
        )
    made = backup.run(empty, NIGHT)
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        name = sql.Identifier(conninfo_to_dict(empty.database_url)["dbname"])
        conn.execute(sql.SQL("drop database {} with (force)").format(name))
        conn.execute(sql.SQL("create database {}").format(name))
    assert backup.restore(empty, made) == 1
    assert rows(empty, "select name from students") == [("하늘",)]
    assert rows(empty, "select count(*) from face.templates") == [(0,)]


def test_restore_never_overwrites(world: World, disk: Path) -> None:
    with_photo(world)
    made = backup.run(world.settings, NIGHT)
    with pytest.raises(BackupFailed, match="비어 있지"):
        backup.restore(world.settings, made)
    with pytest.raises(BackupFailed, match="비어 있지"):
        backup.restore(world.settings, made, database_only=True)


def test_lost_face_key_only_costs_face_registration(world: World, disk: Path, empty: Settings) -> None:
    with_photo(world)
    made = backup.run(world.settings, NIGHT)
    assert backup.restore(replace(empty, face_key=Fernet.generate_key().decode()), made) == 1
    assert rows(empty, "select count(*) from face.templates") == [(0,)]
    assert rows(empty, "select count(*) from students") == [(1,)]


def test_unplugged_disk_is_reported_and_not_replaced_by_a_folder(world: World, disk: Path) -> None:
    disk.rmdir()
    with pytest.raises(BackupFailed, match="디스크"):
        backup.run_and_record(world.settings, world.pool, NIGHT)
    assert not disk.exists()
    assert "한 번도" in world.client().get("/api/today").json()["backup_problem"]
    assert world.client("kim", role="teacher").get("/api/today").json()["backup_problem"] is None


def test_unchanged_photos_share_space_and_old_nights_are_removed(world: World, disk: Path) -> None:
    with_photo(world)
    first = backup.run(world.settings, NIGHT)
    second = backup.run(world.settings, NIGHT + timedelta(days=1))
    photo = "photos/view/1.jpg"
    assert os.stat(first / photo).st_ino == os.stat(second / photo).st_ino
    (disk / "다른 자료").mkdir()
    third = backup.run(world.settings, NIGHT + timedelta(days=backup.KEEP_DAYS, hours=1))
    assert {path.name for path in disk.iterdir()} == {second.name, third.name, "다른 자료"}
    assert (second / photo).stat().st_size > 0


def test_a_failed_backup_leaves_nothing_behind(world: World, disk: Path) -> None:
    broken = replace(world.settings, database_url="postgresql://localhost:1/none")
    with pytest.raises(BackupFailed):
        backup.run(broken, NIGHT)
    assert list(disk.iterdir()) == []


def test_due_once_a_night_even_after_a_power_cut(world: World, disk: Path) -> None:
    def due(now: datetime) -> bool:
        with world.pool.connection() as conn:
            return backup.is_due(conn, now)

    assert due(NIGHT)
    backup.run_and_record(world.settings, world.pool, NIGHT)
    assert not due(NIGHT + timedelta(hours=23, minutes=50))
    assert due(NIGHT + timedelta(hours=24))
    assert due(NIGHT + timedelta(days=1, hours=9))
    with world.pool.connection() as conn:
        assert backup.problem(conn, NIGHT + timedelta(days=1)) is None
        assert "3일" in (backup.problem(conn, NIGHT + timedelta(days=3)) or "")
