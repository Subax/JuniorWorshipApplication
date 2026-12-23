"""보호자 앨범. 자녀가 나온 사진만, 다른 미확인 얼굴은 흐리게 해서 보여 준다."""

import hashlib
import io
import secrets
from datetime import timedelta
from typing import Any

from PIL import Image as Pil
from PIL import ImageFilter

from app.auth import hash_password, password_matches
from app.db import Conn, Row
from app.deps import Refused
from app.faces import Box
from app.images import PhotoStore

VALID = timedelta(days=30)
SESSION = timedelta(hours=12)
MAX_PIN_FAILURES = 10
SHARE_PX = {"view": 1600, "thumb": 480}


class AlbumClosed(Exception):
    """링크가 없거나 만료되었거나 잠긴 앨범."""


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def shareable(conn: Conn, student_id: int) -> list[Row]:
    """얼굴 검사가 끝난 사진만 공유할 수 있다. 검사 전에는 흐리게 할 얼굴을 알 수 없다."""
    return conn.execute(
        """select p.id, a.folder_name from shown_photos p join activities a on a.id = p.activity_id
           join tagged_people pp on pp.photo_id = p.id
           where pp.student_id = %s and p.scanned_with is not null order by a.held_on desc, p.id desc limit 100""",
        (student_id,),
    ).fetchall()


def create(conn: Conn, student_id: int, photo_ids: list[int], teacher_id: int) -> dict[str, Any]:
    allowed = {row["id"] for row in shareable(conn, student_id)}
    if not photo_ids or not set(photo_ids) <= allowed:
        raise Refused("공유할 수 없는 사진이 포함되어 있습니다. 화면을 새로 열어 주세요.")
    token, pin = secrets.token_urlsafe(24), f"{secrets.randbelow(10_000):04d}"
    album = conn.execute(
        """insert into albums (student_id, token_hash, pin_hash, created_by, expires_at)
           values (%s, %s, %s, %s, now() + %s) returning id, expires_at""",
        (student_id, digest(token), hash_password(pin), teacher_id, VALID),
    ).fetchone()
    assert album is not None
    conn.execute(
        "insert into album_photos (album_id, photo_id) select %s, unnest(%s::bigint[])",
        (album["id"], sorted(set(photo_ids))),
    )
    return {"id": album["id"], "token": token, "pin": pin, "expires_at": album["expires_at"]}


def current(conn: Conn, student_id: int) -> list[Row]:
    return conn.execute(
        """select a.id, a.created_at, a.expires_at, a.failures >= %s as locked,
                  (select count(*)::int from album_photos p where p.album_id = a.id) as photos
           from albums a where a.student_id = %s and a.expires_at > now() order by a.id desc""",
        (MAX_PIN_FAILURES, student_id),
    ).fetchall()


def unlock(conn: Conn, token: str, pin: str) -> str | None:
    """비밀번호가 맞으면 열람용 토큰을, 틀리면 None을 돌려준다. 실패 횟수는 호출한 쪽에서 커밋해야 한다."""
    album = conn.execute(
        "select id, pin_hash from albums where token_hash = %s and expires_at > now() and failures < %s for update",
        (digest(token), MAX_PIN_FAILURES),
    ).fetchone()
    if album is None:
        raise AlbumClosed
    if not password_matches(pin, album["pin_hash"]):
        conn.execute("update albums set failures = failures + 1 where id = %s", (album["id"],))
        return None
    conn.execute("update albums set failures = 0 where id = %s", (album["id"],))
    session = secrets.token_urlsafe(32)
    conn.execute(
        "insert into album_sessions (token_hash, album_id, expires_at) values (%s, %s, now() + %s)",
        (digest(session), album["id"], SESSION),
    )
    return session


def opened(conn: Conn, session: str | None) -> Row:
    album = conn.execute(
        """select a.id, a.student_id, s.name, a.expires_at from album_sessions v
           join albums a on a.id = v.album_id join students s on s.id = a.student_id
           where v.token_hash = %s and v.expires_at > now() and a.expires_at > now()""",
        (digest(session or ""),),
    ).fetchone()
    if album is None:
        raise AlbumClosed
    return album


def photos(conn: Conn, album: Row) -> list[Row]:
    # 승인 뒤에 인물 확인이 바뀌었을 수 있으므로 자녀가 나온 사진인지 볼 때마다 다시 확인한다.
    return conn.execute(
        """select p.id, act.held_on, act.name as activity from album_photos ap
           join shown_photos p on p.id = ap.photo_id join activities act on act.id = p.activity_id
           join tagged_people pp on pp.photo_id = p.id and pp.student_id = %s
           where ap.album_id = %s and p.scanned_with is not null order by act.held_on desc, p.id desc""",
        (album["student_id"], album["id"]),
    ).fetchall()


def faces_to_hide(conn: Conn, photo_id: int) -> list[Box]:
    """공유에 동의한 학생으로 확인된 얼굴을 뺀 나머지 전부."""
    row = conn.execute("select unknown_boxes from photos where id = %s", (photo_id,)).fetchone()
    assert row is not None
    unsure = conn.execute(
        "select box from photo_people where photo_id = %s and status in ('ask', 'rejected') and box is not null",
        (photo_id,),
    ).fetchall()
    return [tuple(box) for box in row["unknown_boxes"]] + [tuple(person["box"]) for person in unsure]


def render(store: PhotoStore, photo_id: int, hide: list[Box], px: int) -> bytes:
    image = store.load(photo_id)
    width, height = image.size
    for x, y, w, h in hide:
        margin_x, margin_y = w * 0.25, h * 0.25
        area = (
            max(0, round((x - margin_x) * width)),
            max(0, round((y - margin_y) * height)),
            min(width, round((x + w + margin_x) * width)),
            min(height, round((y + h + margin_y) * height)),
        )
        if area[2] <= area[0] or area[3] <= area[1]:
            continue
        # 6칸으로 줄였다가 키워서 원래 얼굴 정보를 없앤다.
        face = image.crop(area)
        coarse = face.resize((6, 6), Pil.Resampling.BOX).resize(face.size, Pil.Resampling.BICUBIC)
        image.paste(coarse.filter(ImageFilter.GaussianBlur(max(face.size) / 12)), area[:2])
    image.thumbnail((px, px))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()
