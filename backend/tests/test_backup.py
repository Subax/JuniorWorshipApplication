import os
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

from app import backup, db
from app.api import make_services
from app.api_albums import create_public_app
from app.backup import BackupFailed
from app.config import Settings
from app.sources import KST
from app.zones import ALBUM_ROLE, APP_ROLE, ORDER_ROLE
from conftest import DATABASE_KEY, DATABASE_URL, PASSWORD, World, enroll, picture
from order_help import open_desk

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


def test_every_table_comes_back_and_the_public_server_works_again(world: World, disk: Path, empty: Settings) -> None:
    """신청, 입금, 접수함, 원고까지 모든 표가 같고, 새 맥에서도 외부 서버의 역할이 접수함에 넣기만 할 수 있다."""
    desk = open_desk(world)
    for name in ("order_received", "order_paid"):
        desk.admin.post(f"/api/settings/alerts/{name}/approve", json={"template_id": "KA"})
    desk.admin.put("/api/settings/modules", json={"on": ["orders", "captions"]})
    headers, paid = desk.phone(), desk.order()
    desk.pay(headers, paid["deposit_name"], 12_000)
    desk.admin.post("/api/captions/manuscripts", data={"text": "1. 가상의 아침"})
    token = desk.admin.post("/api/captions/links", json={"name": "최가상 목사"}).json()["token"]
    desk.round()
    waiting = desk.order("가상 바다")  # 아직 접수함에 있는 신청, 입금 알림, 원고
    desk.alert(headers, "입금 취소 5,000원 박가상")
    desk.outside.post(f"/api/manuscript/{token}", data={"text": "1. 가상의 저녁"})
    made = backup.run(world.settings, NIGHT)
    assert backup.restore(empty, made) == 0

    tables = [name for (name,) in rows(empty, """select format('%I.%I', schemaname, tablename) from pg_tables
        where schemaname in ('public', 'personal', 'face', 'intake', 'audit')""")]
    filled = {name for name in tables if rows(world.settings, f"select 1 from {name} limit 1")}
    assert {"audit.access_log", "intake.orders", "intake.bank_alerts", "personal.order_people", "personal.deposits", "public.manuscript_inbox"} <= filled
    # 신청 화면의 요청 횟수는 하루만 두는 기록이므로 백업에 남기지 않는다.
    assert rows(world.settings, "select 1 from intake.request_counts") and rows(empty, "select 1 from intake.request_counts") == []
    for name in set(tables) - {"intake.request_counts"}:
        same = f"select md5(string_agg(t::text, '|' order by t::text)) from {name} t"
        assert rows(empty, same) == rows(world.settings, same), name

    url = empty.database_url
    with (
        db.open_pool(url) as pool, db.open_pool(url, role=ALBUM_ROLE, key=DATABASE_KEY) as albums, db.open_pool(url, role=ORDER_ROLE, key=DATABASE_KEY) as orders,
        db.open_pool(url, role=APP_ROLE, key=DATABASE_KEY) as inside,
    ):
        outside = TestClient(create_public_app(make_services(empty, None, None), albums, orders))
        assert outside.get(f"/api/my-order/{waiting['receipt']}").json()["state"] == "waiting"
        new = replace(
            world, pool=pool, album_pool=albums, order_pool=orders, app_pool=inside, settings=replace(empty, public_url="https://album.church.test"),
        )
        again = replace(desk, world=new, outside=outside)
        assert again.order("가상 하늘")["number"] == waiting["number"] + 1
        assert outside.post(f"/api/manuscript/{token}", data={"text": "1. 가상의 밤"}).status_code == 201
        assert outside.post("/api/bank/signal", headers=headers).status_code == 200
        again.round()
    assert rows(empty, "select count(*) from orders") == [(3,)] and rows(empty, "select count(*) from intake.orders") == [(0,)]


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


def test_a_backup_is_closed_to_other_accounts_on_the_mac(world: World, disk: Path) -> None:
    assert backup.run(world.settings, NIGHT).stat().st_mode & 0o077 == 0


def test_restoring_keeps_the_access_records_and_the_logins_as_they_are(world: World, disk: Path, empty: Settings) -> None:
    """이전 자료로 되돌려도 열람 기록이 지워지거나, 바꾼 비밀번호와 끊은 로그인이 되살아나지 않는다."""
    admin, kim, lost = world.client(), world.client("kim", "teacher"), world.client("lee", "teacher")
    child = admin.post("/api/students", json={"name": "하늘", "grade": 3, "consent_signed_on": "2026-12-01"}).json()["id"]
    made = backup.run(world.settings, NIGHT)

    kim.get(f"/api/children/{child}")
    lee = lost.get("/api/me").json()["id"]
    assert admin.post(f"/api/teachers/{lee}/stop").status_code == 200
    late = world.client("late", "teacher")
    late.get(f"/api/children/{child}")
    new = {"current": PASSWORD, "password": "own-virtual-password"}
    assert kim.put("/api/me/password", json=new).status_code == 200
    log = "select id, teacher_id, action, target, at, children, address from audit.access_log order by id"
    logins = "select token_hash, teacher_id, device_id from sessions order by 1"
    accounts = "select id, login_id, name, password_hash, role, active from teachers order by id"

    backup.restore(empty, made, database_only=True)
    assert rows(empty, log) != rows(world.settings, log)
    backup.carry(empty, conninfo_to_dict(world.settings.database_url)["dbname"])
    for query in (log, logins, accounts):
        assert rows(empty, query) == rows(world.settings, query) != []
    # 다음 기록과 계정의 번호가 겹치지 않는다.
    with psycopg.connect(empty.database_url) as conn:
        conn.execute("select audit.record(%s, '가상 기록', '', '{}', false)", (lee,))
        conn.execute("insert into teachers (login_id, name, password_hash, role) values ('next', 'n', 'x', 'teacher')")
        conn.execute("insert into login_devices (teacher_id, token_hash, name, expires_at) values (%s, 'x', 'n', now())", (lee,))
