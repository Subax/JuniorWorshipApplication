"""매일 백업과 복원.

python -m app.backup run
python -m app.backup restore <백업 폴더> [--database-only]
python -m app.backup carry <복원하기 전의 데이터베이스 이름>

백업 디스크는 암호화된 외장 SSD여야 한다. 얼굴 정보 암호화 키(FACE_KEY)는 백업에 넣지 않는다.
"""

import argparse
import os
import shutil
import subprocess
from datetime import datetime, time, timedelta
from pathlib import Path

import psycopg
from cryptography.fernet import InvalidToken
from psycopg.conninfo import make_conninfo
from psycopg_pool import ConnectionPool

from app.config import Settings, settings_from_env
from app.db import Conn, migrate, open_pool
from app.faces import EmbeddingCipher
from app.sources import KST

KEEP_DAYS = 14
"""설계서 기준은 30일 이내 삭제. 동의를 철회한 학생의 정보가 백업에 남는 기간이다."""
STARTS_AT = time(3)
LATE_AFTER = timedelta(days=2)
NAME = "%Y-%m-%d_%H%M%S"
DUMP = "database.dump"


class BackupFailed(Exception):
    pass


def run(settings: Settings, now: datetime, keep: Path | None = None) -> Path:
    """keep은 오래되었어도 이번에는 지우지 않을 백업. 곧 복원할 백업이 먼저 지워지면 안 된다."""
    root = _disk(settings)
    done = _snapshots(root)
    for unfinished in root.glob("*.partial"):
        # 백업 도중 꺼져서 남은 폴더. 지금 진행 중인 다른 백업은 건드리지 않는다.
        if unfinished.stat().st_mtime < now.timestamp() - 86400:
            shutil.rmtree(unfinished, ignore_errors=True)
    final = root / now.strftime(NAME)
    partial = final.with_suffix(".partial")
    partial.mkdir(mode=0o700)  # 이 맥의 다른 계정은 읽지 못하게 한다.
    try:
        _tool("pg_dump", "--format=custom", "--no-unlogged-table-data", f"--file={partial / DUMP}", settings.database_url)
        _tool("pg_restore", "--list", str(partial / DUMP))
        _copy_photos(settings.data_dir / "photos", partial / "photos", done[-1] / "photos" if done else None)
        partial.rename(final)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    for old in done:
        if old != keep and _taken_at(old) < now - timedelta(days=KEEP_DAYS):
            shutil.rmtree(old)
    return final


def is_due(conn: Conn, now: datetime) -> bool:
    """오늘 새벽 이후에 성공한 백업이 없으면 True. 밤사이 꺼져 있었어도 켜진 뒤에 실행된다."""
    start = datetime.combine(now.date(), STARTS_AT, KST)
    if now < start:
        start -= timedelta(days=1)
    row = conn.execute("select finished_at from backup_status").fetchone()
    assert row is not None
    return row["finished_at"] is None or row["finished_at"] < start


def run_and_record(settings: Settings, pool: ConnectionPool[Conn], now: datetime, keep: Path | None = None) -> Path:
    try:
        made = run(settings, now, keep)
    except (BackupFailed, OSError) as error:
        with pool.connection() as conn:
            conn.execute("update backup_status set error = %s", (str(error),))
        raise
    with pool.connection() as conn:
        conn.execute("update backup_status set finished_at = %s, error = null", (now,))
    return made


def problem(conn: Conn, now: datetime) -> str | None:
    """관리자에게 보여 줄 문구. 백업이 이틀 넘게 없으면 알린다."""
    row = conn.execute("select finished_at, error from backup_status").fetchone()
    assert row is not None
    finished = row["finished_at"]
    if finished is None:
        return "백업이 아직 한 번도 완료되지 않았습니다." if row["error"] else None
    if now - finished < LATE_AFTER:
        return None
    return f"{(now - finished).days}일 동안 백업이 없습니다. 백업 디스크 연결을 확인해 주세요."


def available(settings: Settings) -> list[dict[str, str]]:
    """복원할 수 있는 백업. 최근 것부터."""
    return [{"name": path.name, "taken_at": _taken_at(path).isoformat()} for path in reversed(_snapshots(_disk(settings)))]


def find(settings: Settings, name: str) -> Path:
    """목록에 있는 이름만 받는다. 다른 폴더의 주소는 거절된다."""
    for path in _snapshots(_disk(settings)):
        if path.name == name:
            return path
    raise BackupFailed("백업을 찾을 수 없습니다. 목록을 새로 열어 주세요.")


def restore(settings: Settings, snapshot: Path, database_only: bool = False) -> int:
    """비어 있는 데이터베이스와 사진 폴더에만 복원한다. 다시 등록이 필요한 얼굴 수를 돌려준다."""
    dump = snapshot / DUMP
    if not dump.is_file():
        raise BackupFailed(f"백업 폴더가 아닙니다: {snapshot}")
    photos = settings.data_dir / "photos"
    if not database_only and photos.exists() and any(photos.iterdir()):
        raise BackupFailed(f"사진 폴더가 비어 있지 않습니다: {photos}")
    with psycopg.connect(settings.database_url) as conn:
        if conn.execute("select 1 from pg_tables where schemaname = 'public' limit 1").fetchone():
            raise BackupFailed("데이터베이스가 비어 있지 않습니다. 새 데이터베이스를 만든 뒤 복원해 주세요.")
    _tool(
        "pg_restore", "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction",
        f"--dbname={settings.database_url}", str(dump),
    )
    if not database_only:
        _copy_photos(snapshot / "photos", photos, None)
    return _drop_unreadable_faces(settings)


CARRIED = """
update teachers set kakao_id = null;
insert into teachers (id, login_id, name, password_hash, role) overriding system value
  select id, login_id, name, password_hash, role from old_teachers where id not in (select id from teachers);
update teachers set view_only = false;
update teachers t set password_hash = o.password_hash, password_temporary = o.password_temporary, role = o.role, active = o.active, kakao_id = o.kakao_id,
    serves_from = o.serves_from, serves_until = o.serves_until, view_only = o.view_only
  from old_teachers o where o.id = t.id;
delete from login_codes; delete from login_waits; delete from device_codes; delete from sessions; delete from login_devices; delete from tablet_pin;
insert into login_devices overriding system value select * from old_login_devices;
insert into sessions select * from old_sessions;
insert into tablet_pin select * from old_tablet_pin;
insert into audit.access_log overriding system value select * from old_access_log o where o.id > (select coalesce(max(id), 0) from audit.access_log);
select setval(pg_get_serial_sequence(name, 'id'), last) from (
  select 'teachers' as name, max(id) as last from teachers union all select 'login_devices', max(id) from login_devices
  union all select 'audit.access_log', max(id) from audit.access_log) t where last is not null;
"""


def carry(settings: Settings, previous: str) -> None:
    """복원한 자료에, 복원하기 전의 계정과 로그인, 그 사이의 접속과 열람 기록을 옮긴다. 두 자료의 버전은 같아야 한다.

    옮기지 않으면 이전 백업으로 되돌려 열람 기록을 지울 수 있고, 바꾼 비밀번호와 로그아웃한 기기가 되살아난다.
    """
    with psycopg.connect(make_conninfo(settings.database_url, dbname=previous)) as old, psycopg.connect(settings.database_url) as new:
        for table in ("teachers", "login_devices", "sessions", "tablet_pin", "audit.access_log"):
            copy = f"old_{table.removeprefix('audit.')}"
            new.execute(f"create temp table {copy} (like {table})")
            with old.cursor().copy(f"copy {table} to stdout") as source, new.cursor().copy(f"copy {copy} from stdin") as target:
                for part in source:
                    target.write(part)
        new.execute(CARRIED)


def _drop_unreadable_faces(settings: Settings) -> int:
    """암호화 키를 잃어버린 경우 읽을 수 없는 얼굴 정보를 지운다. 학생은 다시 등록하면 된다."""
    cipher = EmbeddingCipher(settings.face_key)
    dropped = 0
    with open_pool(settings.database_url) as pool, pool.connection() as conn:
        # 이전 버전에서 만든 백업은 표의 이름과 위치가 다르다. 지금 버전으로 맞춘 뒤 읽는다.
        migrate(conn)
        for row in conn.execute("select id, embedding from face.templates").fetchall():
            try:
                cipher.open(row["embedding"])
            except InvalidToken:
                conn.execute("delete from face.templates where id = %s", (row["id"],))
                dropped += 1
    return dropped


def _disk(settings: Settings) -> Path:
    root = settings.backup_dir
    if root is None:
        raise BackupFailed("BACKUP_DIR이 설정되지 않았습니다.")
    # 디스크가 빠져 있을 때 폴더를 새로 만들면 맥미니 안에 백업이 쌓이므로 만들지 않는다.
    if not root.is_dir():
        raise BackupFailed(f"백업 디스크를 찾을 수 없습니다: {root}")
    return root


def _taken_at(snapshot: Path) -> datetime:
    return datetime.strptime(snapshot.name, NAME).replace(tzinfo=KST)


def _snapshots(root: Path) -> list[Path]:
    found = []
    for path in root.iterdir():
        try:
            _taken_at(path)
        except ValueError:
            continue
        found.append(path)
    return sorted(found)


def _copy_photos(source: Path, target: Path, previous: Path | None) -> None:
    """바뀌지 않은 사진은 이전 백업과 같은 파일을 가리키게 해서 공간을 아낀다."""
    target.mkdir(parents=True, exist_ok=True)
    for photo in source.glob("*/*.jpg"):
        name = photo.relative_to(source)
        copy = target / name
        copy.parent.mkdir(exist_ok=True)
        old = previous / name if previous else None
        if old is None or not _same(photo, old) or not _link(old, copy):
            shutil.copy2(photo, copy)


def _same(a: Path, b: Path) -> bool:
    if not b.exists():
        return False
    x, y = a.stat(), b.stat()
    return x.st_size == y.st_size and int(x.st_mtime) == int(y.st_mtime)


def _link(old: Path, new: Path) -> bool:
    try:
        os.link(old, new)
    except OSError:
        return False
    return True


def _tool(*command: str) -> None:
    try:
        result = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError:
        raise BackupFailed(f"PostgreSQL 도구를 찾을 수 없습니다: {command[0]}") from None
    if result.returncode != 0:
        raise BackupFailed(f"{command[0]} 실패: {result.stderr.strip()[-500:]}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.backup")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run").add_argument("--keep", type=Path)
    back = commands.add_parser("restore")
    back.add_argument("snapshot", type=Path)
    back.add_argument("--database-only", action="store_true")
    commands.add_parser("carry").add_argument("previous")
    args = parser.parse_args()
    settings = settings_from_env()
    try:
        if args.command == "carry":
            return carry(settings, args.previous)
        if args.command == "run":
            with open_pool(settings.database_url) as pool:
                print(run_and_record(settings, pool, datetime.now(KST), args.keep))
            return
        dropped = restore(settings, args.snapshot, args.database_only)
    except BackupFailed as error:
        raise SystemExit(str(error)) from None
    print("복원이 완료되었습니다. 백업 이후에 동의를 철회한 학생은 앱에서 다시 철회해 주세요.")
    print("백업 이후에 잃어버린 기기나 사용을 중지한 계정이 있으면 앱의 '선생님과 권한'에서 다시 로그아웃하거나 중지해 주세요.")
    if dropped:
        print(f"얼굴 정보 {dropped}개는 암호화 키가 달라 삭제했습니다. 해당 학생은 얼굴을 다시 등록해 주세요.")


if __name__ == "__main__":
    main()
