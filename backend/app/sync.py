"""드라이브에서 사진을 가져와 분류한다.

모든 단계는 데이터베이스에 남은 상태에서 다음 할 일을 정하므로,
중간에 꺼져도 다시 실행하면 이어서 진행된다.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal, LiteralString

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app import preferences, todos
from app.config import Church
from app.db import Conn, Row
from app.faces import EmbeddingCipher, FaceEngine, Matches, Roster, match_faces
from app.folders import Activity, FolderNameError, parse_folder, upcoming_sunday
from app.images import PhotoStore, UnreadableImage, decode, pixels
from app.sources import Listing, PhotoSource, RemoteFolder, RemotePhoto, SourceError

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class _Issue:
    drive_id: str
    name: str
    reason: str
    link: str | None


@dataclass(frozen=True)
class _Snapshot:
    activities: dict[str, tuple[Activity, RemoteFolder]]
    photos: list[tuple[str, RemotePhoto]]
    issues: list[_Issue]


class PhotoSync:
    def __init__(
        self,
        pool: ConnectionPool[Conn],
        open_source: Callable[[Conn], PhotoSource | None],
        engine: FaceEngine | None,
        store: PhotoStore,
        cipher: EmbeddingCipher,
        church: Church,
    ) -> None:
        self._pool = pool
        self._open_source = open_source
        self._engine = engine
        self._store = store
        self._cipher = cipher
        self._church = church
        """설정 파일의 값. 화면에서 바꾼 기준은 실행할 때마다 다시 읽는다."""

    def run_once(self, today: date) -> None:
        self._delete_expired_faces(today)
        source, error = None, None
        try:
            with self._pool.connection() as conn:
                source = self._open_source(conn)
            if source is not None:
                self._mirror(source, today)
                self._import_new(source)
        except SourceError as failure:
            log.warning("사진 동기화 실패: %s", failure)
            error = str(failure)
        with self._pool.connection() as conn:
            if source is not None or error is not None:
                conn.execute("update sync_status set finished_at = now(), error = %s", (error,))
            todos.keep(
                conn, error is not None, "drive-offline", "연결", "구글 드라이브 연결이 끊겨 사진을 가져오지 못합니다",
                "#/connections", "admin",
            )
        if self._engine is not None:
            self._scan_new(self._engine)

    def _delete_expired_faces(self, today: date) -> None:
        with self._pool.connection() as conn:
            conn.execute("delete from face.templates where expires_on <= %s", (today,))

    def _mirror(self, source: PhotoSource, today: date) -> None:
        # 목록 전체를 읽은 뒤에만 반영한다. 도중에 실패하면 기존 사진이 숨겨지지 않는다.
        root = source.list_folder(None)
        sunday = Activity(upcoming_sunday(today), None).folder_name
        if all(folder.name.strip() != sunday for folder in root.folders):
            root.folders.append(source.create_folder(sunday))
        snapshot = _take_snapshot(root, source.list_folder)
        with self._pool.connection() as conn:
            _save_snapshot(conn, snapshot)

    def _import_new(self, source: PhotoSource) -> None:
        with self._pool.connection() as conn:
            waiting = conn.execute(
                "select id, drive_id from photos where state = 'new' and missing_since is null order by id desc"
            ).fetchall()
        for photo in waiting:
            try:
                width, height = self._store.save(photo["id"], decode(source.download(photo["drive_id"])))
            except (SourceError, UnreadableImage) as failure:
                log.warning("사진 %s 가져오기 실패: %s", photo["id"], type(failure).__name__)
                with self._pool.connection() as conn:
                    conn.execute(
                        """update photos set attempts = attempts + 1,
                           state = case when attempts + 1 >= %s then 'failed' else 'new' end
                           where id = %s""",
                        (MAX_ATTEMPTS, photo["id"]),
                    )
                continue
            with self._pool.connection() as conn:
                conn.execute(
                    "update photos set state = 'ready', width = %s, height = %s where id = %s",
                    (width, height, photo["id"]),
                )

    def _scan_new(self, engine: FaceEngine) -> None:
        with self._pool.connection() as conn:
            waiting = conn.execute(
                "select id from shown_photos where scanned_with is distinct from %s order by id desc", (engine.name,)
            ).fetchall()
            roster = load_roster(conn, engine.name, self._cipher, "photo")
            limits = preferences.current(conn, self._church).faces
        for photo in waiting:
            try:
                image = self._store.load(photo["id"])
            except FileNotFoundError:
                with self._pool.connection() as conn:
                    conn.execute("update photos set state = 'new' where id = %s", (photo["id"],))
                continue
            faces = engine.find(pixels(image))
            matches = match_faces(faces, roster, limits)
            with self._pool.connection() as conn:
                _save_matches(conn, photo["id"], matches, engine.name)


def load_roster(conn: Conn, model: str, cipher: EmbeddingCipher, purpose: Literal["photo", "face"]) -> Roster:
    """해당 용도에 동의한 학생의 얼굴만 불러온다."""
    consents: LiteralString = "photo_consents" if purpose == "photo" else "face_login_consents"
    roster: Roster = {}
    for row in conn.execute(
        f"select student_id, embedding from face.templates join {consents} using (student_id) join students s on s.id = student_id where model = %s and s.archived_on is null", (model,)
    ):
        roster.setdefault(row["student_id"], []).append(cipher.open(row["embedding"]))
    return roster


def _take_snapshot(root: Listing, list_folder: Callable[[str], Listing]) -> _Snapshot:
    snapshot = _Snapshot({}, [], [])
    for photo in root.photos:
        snapshot.issues.append(_Issue(photo.id, photo.name, "활동 폴더 밖에 있는 사진입니다. 날짜 폴더로 옮겨 주세요.", photo.link))
    for folder in root.folders:
        try:
            activity = parse_folder(folder.name)
        except FolderNameError as error:
            snapshot.issues.append(_Issue(folder.id, folder.name, str(error), folder.link))
            continue
        inside = list_folder(folder.id)
        snapshot.activities.setdefault(activity.folder_name, (activity, folder))
        snapshot.photos.extend((activity.folder_name, photo) for photo in inside.photos)
        snapshot.issues.extend(
            _Issue(sub.id, f"{folder.name}/{sub.name}", "폴더 안의 폴더는 읽지 않습니다. 사진을 날짜 폴더로 옮겨 주세요.", sub.link)
            for sub in inside.folders
        )
        snapshot.issues.extend(
            _Issue(other.id, f"{folder.name}/{other.name}", "사진이 아닌 파일은 갤러리에 표시되지 않습니다.", other.link)
            for other in inside.others
        )
    return snapshot


def save_activity(conn: Conn, activity: Activity, link: str | None) -> int:
    row = conn.execute(
        """insert into activities (held_on, name, folder_name, drive_link) values (%s, %s, %s, %s)
           on conflict (folder_name) do update set drive_link = excluded.drive_link returning id""",
        (activity.held_on, activity.name, activity.folder_name, link),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def _save_uploader(conn: Conn, photo: RemotePhoto) -> int:
    row = conn.execute(
        """insert into uploaders (identity, email, display_name) values (%s, %s, %s)
           on conflict (identity) do update set display_name = excluded.display_name returning id""",
        (photo.uploader_email or photo.uploader_name, photo.uploader_email, photo.uploader_name),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def _save_snapshot(conn: Conn, snapshot: _Snapshot) -> None:
    activity_ids = {
        name: save_activity(conn, activity, folder.link) for name, (activity, folder) in snapshot.activities.items()
    }
    # 드라이브에서 사라진 폴더에는 더 올릴 수 없으므로 링크만 지운다.
    conn.execute("update activities set drive_link = null where folder_name <> all(%s)", (list(activity_ids),))
    uploader_ids: dict[tuple[str | None, str], int] = {}
    for folder_name, photo in snapshot.photos:
        who = (photo.uploader_email, photo.uploader_name)
        if who not in uploader_ids:
            uploader_ids[who] = _save_uploader(conn, photo)
        conn.execute(
            """insert into photos (drive_id, activity_id, uploader_id, file_name, drive_link, uploaded_at, taken_at)
               values (%s, %s, %s, %s, %s, %s, %s)
               on conflict (drive_id) do update set activity_id = excluded.activity_id,
                 file_name = excluded.file_name, missing_since = null""",
            (photo.id, activity_ids[folder_name], uploader_ids[who], photo.name, photo.link, photo.uploaded_at, photo.taken_at),
        )
    present = [photo.id for _, photo in snapshot.photos]
    conn.execute(
        "update photos set missing_since = now() where missing_since is null and drive_id <> all(%s)", (present,)
    )
    conn.execute("delete from drive_issues")
    for issue in snapshot.issues:
        conn.execute(
            "insert into drive_issues (drive_id, name, reason, drive_link) values (%s, %s, %s, %s) on conflict do nothing",
            (issue.drive_id, issue.name, issue.reason, issue.link),
        )


def _save_matches(conn: Conn, photo_id: int, matches: Matches, model: str) -> None:
    # 동의 철회와 동시에 실행돼도 태그가 남지 않도록 동의 행을 잠근다.
    consented = {row["student_id"] for row in conn.execute("select student_id from photo_consents for share")}
    conn.execute("delete from photo_people where photo_id = %s and status in ('auto', 'ask')", (photo_id,))
    found: list[Row] = [
        {"photo": photo_id, "student": m.student_id, "status": status, "score": m.score, "box": list(m.box)}
        for status, group in (("auto", matches.auto), ("ask", matches.ask))
        for m in group
        if m.student_id in consented
    ]
    for person in found:
        conn.execute(
            """insert into photo_people (photo_id, student_id, status, score, box)
               values (%(photo)s, %(student)s, %(status)s, %(score)s, %(box)s)
               on conflict (photo_id, student_id) do update set score = excluded.score, box = excluded.box""",
            person,
        )
    # 그 사이에 동의가 철회된 얼굴도 보호자 앨범에서는 흐리게 처리한다.
    dropped = [m.box for m in matches.auto + matches.ask if m.student_id not in consented]
    hidden = [list(box) for box in matches.unknown + dropped]
    conn.execute(
        "update photos set scanned_with = %s, unknown_boxes = %s, unknown_faces = %s where id = %s",
        (model, Jsonb(hidden), len(hidden), photo_id),
    )
