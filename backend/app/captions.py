"""예배 자막: 원고 받기, 초안, 확인할 곳, 확인 완료, 글 파일.

상태는 저장하지 않고 worship_weeks의 판 번호로 계산한다.
- 초안: 원고에서 만든 그대로
- 확인 중: 사람이 고치거나 확인하기 시작함. 확인 완료 뒤 방송실 검사를 기다리는 동안도 여기에 든다
- 방송 준비 완료: 지금 판이 방송실의 자막과 같음
"""

import hashlib
import re
import secrets
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Any, Literal, LiteralString

from psycopg.types.json import Jsonb

from app import auth, manuscript, songs, studio
from app.auth import Teacher
from app.config import Captions
from app.db import Conn, Row
from app.folders import SUNDAY, upcoming_sunday
from app.forms import BadValue, Refused
from app.manuscript import Kind, Reading
from app.privacy import name_check, refuse_names
from app.sources import KST

State = Literal["draft", "review", "ready"]
MAX_TEXT = 20_000
NAMES_HIDDEN = "[학생 정보 가림]"
_NOT_IN_FILE_NAMES = re.compile(r'[/\\:*?"<>|\x00-\x1f]+')


# 원고 받기


def receive(conn: Conn, text: str, kind: Kind | None, held_on: date | None, sender: str, today: date) -> date:
    """새 판본을 저장하고 초안을 다시 만든다. 바뀌지 않은 장은 사람이 고친 글과 확인을 유지한다."""
    text = manuscript.tidy(text)
    if not text:
        raise BadValue("원고가 비어 있습니다.")
    kind = kind or manuscript.kind_of(text)
    if kind is None:
        raise BadValue("송리스트인지 설교 자료인지 알 수 없습니다. 종류를 선택해 주세요.")
    reading = manuscript.read(kind, text, today)
    written = reading.held_on if reading.held_on and reading.held_on.weekday() == SUNDAY else None
    held_on = held_on or written or upcoming_sunday(today)
    if held_on.weekday() != SUNDAY:
        raise BadValue("주일 날짜를 선택해 주세요.")
    conn.execute("insert into worship_weeks (held_on) values (%s) on conflict do nothing", (held_on,))
    week = lock(conn, held_on)
    first = conn.execute("select 1 from manuscripts where held_on = %s", (held_on,)).fetchone() is None
    before = _kept(conn, held_on, kind) if reading.songs or reading.blocks else None
    conn.execute(
        "insert into manuscripts (held_on, kind, text, sender, before) values (%s, %s, %s, %s, %s)",
        (held_on, kind, text, sender, None if before is None else Jsonb(before)),
    )
    # 읽을 내용이 없는 글("감사합니다" 등)은 지금의 초안을 지우지 않고 '확인할 곳'에만 나온다.
    if reading.songs:
        _put_songs(conn, held_on, reading)
    if reading.blocks:
        _put_slides(conn, held_on, reading)
    if not first:
        _changed(conn, held_on, touched=week["touched"] or week["confirmed_revision"] is not None)
    return held_on


def _put_slides(conn: Conn, held_on: date, reading: Reading) -> None:
    kept: dict[str, list[Row]] = {}
    edited: dict[str, str] = {}
    for row in conn.execute("delete from caption_slides where held_on = %s returning *", (held_on,)).fetchall():
        kept.setdefault(row["source"], []).append(row)
        if row["body"] != manuscript.block(row["name"], row["source"]).body:
            edited[row["name"]] = row["body"]
    for place, block in enumerate(reading.blocks, start=1):
        old = kept[block.source].pop(0) if kept.get(block.source) else None
        if old is None and block.name in edited:
            block.unsure.append(f"사람이 고친 글이 새 원고로 바뀌었습니다. 고쳤던 글: {edited[block.name]}")
        values = old or asdict(block)
        conn.execute(
            """insert into caption_slides (held_on, place, name, source, body, note, video, unsure)
               values (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (held_on, place, block.name, block.source, values["body"], values["note"], values["video"], values["unsure"]),
        )


def _put_songs(conn: Conn, held_on: date, reading: Reading) -> None:
    old = {
        songs.key(row["title"]): row
        for row in conn.execute("delete from worship_songs where held_on = %s returning *", (held_on,)).fetchall()
    }
    for place, song in enumerate(reading.songs, start=1):
        kept: Row = old.get(songs.key(song.title), {})
        conn.execute(
            """insert into worship_songs (held_on, place, title, marks, note, unsure, library_uuid, linked_title, by_hand, lyrics)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                held_on, place, song.title, song.marks, song.note, song.unsure,
                kept.get("library_uuid"), kept.get("linked_title"), kept.get("by_hand", False), kept.get("lyrics"),
            ),
        )
    songs.link_sure_ones(conn, held_on)


# 원고 취소

_DRAFTS: dict[str, tuple[LiteralString, LiteralString]] = {
    "songs": ("worship_songs", "held_on, place, title, marks, note, unsure, library_uuid, linked_title, by_hand, lyrics"),
    "sermon": ("caption_slides", "held_on, place, name, source, body, note, video, unsure"),
}


def _kept(conn: Conn, held_on: date, kind: Kind) -> list[Any]:
    table, columns = _DRAFTS[kind]
    row = conn.execute(
        f"select coalesce(jsonb_agg(to_jsonb(t)), '[]') as rows from (select {columns} from {table} where held_on = %s order by place) t",
        (held_on,),
    ).fetchone()
    assert row is not None
    found: list[Any] = row["rows"]
    return found


def withdraw(conn: Conn, manuscript_id: int) -> tuple[date, bool] | None:
    """잘못 등록한 원고 한 건을 취소한다. 그 원고가 바꾸기 전의 곡 연결, 가사, 고친 글이 되살아난다.

    주일과, 그 주일에 남은 내용이 있는지를 돌려준다. 없는 원고면 None.
    """
    found = conn.execute("select held_on from manuscripts where id = %s", (manuscript_id,)).fetchone()
    if found is None:
        return None
    held_on: date = found["held_on"]
    week = lock(conn, held_on)
    paper = conn.execute("delete from manuscripts where id = %s returning kind, before", (manuscript_id,)).fetchone()
    if paper is None:
        return None
    if paper["before"] is not None:
        _undo(conn, held_on, manuscript_id, paper["kind"], paper["before"])
    _changed(conn, held_on, touched=week["touched"] or week["confirmed_revision"] is not None)
    left = conn.execute(
        """select 1 from manuscripts where held_on = %(day)s union all select 1 from caption_files where held_on = %(day)s
           union all select 1 from deliveries where held_on = %(day)s limit 1""",
        {"day": held_on},
    ).fetchone()
    if left is None:
        # 방송실로 보낸 적이 없는 주일이면 원고를 받기 전처럼 비운다.
        for table in ("caption_checks", "caption_slides", "worship_songs", "worship_weeks"):
            conn.execute(f"delete from {table} where held_on = %s", (held_on,))
    return held_on, left is not None


def _undo(conn: Conn, held_on: date, manuscript_id: int, kind: Kind, before: list[Any]) -> None:
    later = conn.execute(
        "select min(id) as id from manuscripts where held_on = %s and kind = %s and id > %s and before is not null", (held_on, kind, manuscript_id)
    ).fetchone()
    if later and later["id"]:
        # 초안은 나중 원고의 것이므로 그대로 둔다. 나중 원고까지 취소하면 이 원고의 앞으로 돌아간다.
        conn.execute("update manuscripts set before = %s where id = %s", (Jsonb(before), later["id"]))
        return
    table, columns = _DRAFTS[kind]
    conn.execute(f"delete from {table} where held_on = %s", (held_on,))
    conn.execute(f"insert into {table} ({columns}) select {columns} from jsonb_populate_recordset(null::{table}, %s)", (Jsonb(before),))
    if kind == "songs":
        songs.follow_new_ids(conn, held_on)
        songs.link_sure_ones(conn, held_on)


def collect(conn: Conn, today: date) -> None:
    """외부 접수함에 들어온 원고를 옮기고 접수함을 비운다. 읽을 수 없는 글도 버리지 않는다."""
    rows = conn.execute(
        """delete from manuscript_inbox i using manuscript_links l where l.token_hash = i.token_hash
           returning i.id, i.held_on, i.kind, i.text, l.name"""
    ).fetchall()
    check = name_check(conn) if rows else None
    for row in sorted(rows, key=lambda row: row["id"]):
        assert check is not None
        text = row["text"]
        # 보낸 분에게 되물을 수 없으므로, 학생 정보만 가리고 '확인할 곳'에 남긴다.
        for name in check.find(text).sure:
            text = text.replace(name, NAMES_HIDDEN)
        held_on = row["held_on"] if row["held_on"] and row["held_on"].weekday() == SUNDAY else None
        receive(conn, text, row["kind"] or manuscript.kind_of(text) or "sermon", held_on, row["name"], today)


# 원고 링크


def add_link(conn: Conn, name: str, teacher_id: int) -> str:
    token = secrets.token_urlsafe(24)
    conn.execute(
        "insert into manuscript_links (name, token_hash, created_by) values (%s, %s, %s)", (name, auth.digest(token), teacher_id)
    )
    return token


# 고치기


def lock(conn: Conn, held_on: date) -> Row:
    row = conn.execute("select * from worship_weeks where held_on = %s for update", (held_on,)).fetchone()
    if row is None:
        raise Refused("이 주일의 원고가 아직 없습니다.")
    return row


def _changed(conn: Conn, held_on: date, touched: bool = True) -> None:
    conn.execute("update worship_weeks set revision = revision + 1, touched = %s where held_on = %s", (touched, held_on))


def _same(conn: Conn, held_on: date, seen: int | None) -> None:
    """seen은 고친 사람이 화면에서 본 판. 그사이 다른 사람이 고쳤으면 덮어쓰지 않는다."""
    if seen is not None and lock(conn, held_on)["revision"] != seen:
        raise Refused("그사이 다른 사람이 내용을 바꿨습니다. 화면을 새로 열어 확인해 주세요.")


def edit_slide(conn: Conn, slide_id: int, body: str, note: str, video: bool, seen: int | None = None) -> tuple[date, str | None] | None:
    """고친 주일과 안내 문구. 없는 자료면 None."""
    warning = refuse_names(conn, body, note)
    row = conn.execute("select held_on, body, note, video from caption_slides where id = %s", (slide_id,)).fetchone()
    if row is None:
        return None
    _same(conn, row["held_on"], seen)
    body = "" if video else manuscript.tidy(body)
    if (body, note, video) != (row["body"], row["note"], row["video"]):
        lock(conn, row["held_on"])
        conn.execute(
            "update caption_slides set body = %s, note = %s, video = %s, unsure = '{}' where id = %s", (body, note, video, slide_id)
        )
        _changed(conn, row["held_on"])
    return row["held_on"], warning


def link_song(conn: Conn, song_id: int, uuid: str | None, by_hand: bool, seen: int | None = None) -> date | None:
    found = conn.execute("select title from studio_library where uuid = %s", (uuid,)).fetchone()
    if uuid and found is None:
        raise Refused("보관함에서 이 곡을 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    return _set_song(conn, song_id, uuid, by_hand and not uuid, None, found["title"] if found else None, seen)


def write_lyrics(
    conn: Conn, song_id: int, text: str, lines: int | None, seen: int | None = None
) -> tuple[date | None, str | None]:
    warning = refuse_names(conn, text)
    slides = manuscript.split(text, lines)
    if not slides:
        raise BadValue("가사를 입력해 주세요.")
    return _set_song(conn, song_id, None, False, "\n\n".join(slides), None, seen), warning


def add_lyrics(conn: Conn, held_on: date, given: list[tuple[str, str]]) -> list[str]:
    """제목이 같고 아직 연결되지 않은 곡에 가사를 넣는다. 쓰지 않은 가사의 제목을 돌려준다."""
    open_songs = {
        songs.key(row["title"]): row["id"]
        for row in conn.execute(
            "select id, title from worship_songs where held_on = %s and library_uuid is null and not by_hand", (held_on,)
        ).fetchall()
    }
    unused = []
    for title, text in given:
        song_id = open_songs.get(songs.key(title))
        if song_id is None:
            unused.append(title)
        else:
            write_lyrics(conn, song_id, text, None)
    return unused


def link_songs(conn: Conn, today: date) -> None:
    """보관함이 바뀐 뒤 앞으로의 주일에서 고유번호가 바뀐 곡과 연결되지 않은 곡을 다시 찾는다."""
    for row in conn.execute("select held_on, touched from worship_weeks where held_on >= %s", (today,)).fetchall():
        songs.follow_new_ids(conn, row["held_on"])
        if songs.link_sure_ones(conn, row["held_on"]):
            _changed(conn, row["held_on"], row["touched"])


def _set_song(
    conn: Conn, song_id: int, uuid: str | None, by_hand: bool, lyrics: str | None, title: str | None, seen: int | None
) -> date | None:
    row = conn.execute("select held_on, library_uuid, by_hand, lyrics from worship_songs where id = %s", (song_id,)).fetchone()
    if row is None:
        return None
    held_on: date = row["held_on"]
    _same(conn, held_on, seen)
    if (uuid, by_hand, lyrics) != (row["library_uuid"], row["by_hand"], row["lyrics"]):
        lock(conn, held_on)
        conn.execute(
            "update worship_songs set library_uuid = %s, linked_title = %s, by_hand = %s, lyrics = %s where id = %s",
            (uuid, title, by_hand, lyrics, song_id),
        )
        _changed(conn, held_on)
    return held_on


# 확인할 곳


def view(conn: Conn, held_on: date, style: Captions) -> dict[str, Any] | None:
    """한 주의 자막 화면에 필요한 모든 것."""
    week = conn.execute(
        """select w.*, c.name as confirmed_name, v.name as verified_name from worship_weeks w
           left join teachers c on c.id = w.confirmed_by left join teachers v on v.id = w.verified_by where w.held_on = %s""",
        (held_on,),
    ).fetchone()
    if week is None:
        return None
    papers = conn.execute(
        "select id, kind, sender, received_at, text from manuscripts where held_on = %s order by id desc", (held_on,)
    ).fetchall()
    readings = {kind: _readings(papers, kind) for kind in ("sermon", "songs")}
    slides = conn.execute("select * from caption_slides where held_on = %s order by place", (held_on,)).fetchall()
    chosen = conn.execute(
        """select s.*, l.title as library_title from worship_songs s
           left join studio_library l on l.uuid = s.library_uuid where s.held_on = %s order by s.place""",
        (held_on,),
    ).fetchall()
    done = {row["key"] for row in conn.execute("select key from caption_checks where held_on = %s", (held_on,))}
    checks = _checks(held_on, readings, slides, chosen, style)
    for check in checks:
        check["done"] = check["key"] in done
    titles = songs.library(conn)
    checks_left = sum(not check["done"] for check in checks)
    # 확인 완료한 뒤에도 보관함이나 기준이 바뀌면 확인할 곳이 새로 생길 수 있다. 모두 확인하면 다시 돌아온다.
    confirmed = week["confirmed_revision"] == week["revision"] and not checks_left
    ready = confirmed and state(week) == "ready"
    sermon = readings["sermon"][-1] if readings["sermon"] else None
    return {
        "held_on": held_on,
        "state": "review" if state(week) == "ready" and not ready else state(week),
        "revision": week["revision"],
        "confirmed": {"by": week["confirmed_name"], "at": week["confirmed_at"]} if confirmed else None,
        "ready": {"by": week["verified_name"], "at": week["verified_at"]} if ready else None,
        "reopened": week["confirmed_revision"] is not None and week["confirmed_revision"] != week["revision"],
        "title": sermon.title if sermon else None,
        "passage": sermon.passage if sermon else None,
        "notes": [note for kind in readings.values() for reading in kind for note in reading.notes],
        "manuscripts": papers,
        "slides": [_slide(row) for row in slides],
        "songs": [_song(row, titles) for row in chosen],
        "checks": checks,
        "checks_left": checks_left,
        "font": style.font,
        "delivery": studio.delivery(conn, held_on, week["revision"]) if confirmed else None,
    }


def state(week: Row) -> State:
    if week["verified_revision"] == week["revision"]:
        return "ready"
    return "review" if week["touched"] or week["confirmed_revision"] == week["revision"] else "draft"


def _readings(papers: list[Row], kind: str) -> list[Reading]:
    """최근 판본부터 지금 초안의 원고까지. 마지막이 초안의 원고이고, 그 앞은 읽을 내용이 없던 글이다."""
    found = []
    for paper in papers:
        if paper["kind"] == kind:
            found.append(manuscript.read(paper["kind"], paper["text"], paper["received_at"].astimezone(KST).date()))
            if found[-1].songs or found[-1].blocks:
                break
    return found


def _slide(row: Row) -> dict[str, Any]:
    found = manuscript.reference(row["body"])
    return {
        "id": row["id"], "name": row["name"], "body": row["body"], "parts": manuscript.parts(row["body"]), "source": row["source"],
        "note": row["note"], "video": row["video"], "reference": {"passage": found.passage, "version": found.version} if found else None,
    }


def _song(row: Row, titles: list[Row]) -> dict[str, Any]:
    linked = {"uuid": row["library_uuid"], "title": row["library_title"]} if row["library_title"] else None
    how = "library" if linked else "by_hand" if row["by_hand"] else "lyrics" if row["lyrics"] else "missing"
    return {
        "id": row["id"], "title": row["title"], "marks": row["marks"], "note": row["note"], "how": how, "linked": linked,
        "candidates": songs.candidates(row["title"], titles) if how == "missing" else [],
        "lyrics": row["lyrics"], "slides": manuscript.split(row["lyrics"] or ""),
    }


def _checks(
    held_on: date, readings: dict[str, list[Reading]], slides: list[Row], chosen: list[Row], style: Captions
) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def add(kind: str, where: str, reason: str, content: str, slide_id: int | None = None, song_id: int | None = None) -> None:
        # 내용으로 key를 만든다. 내용이 바뀐 곳만 다시 확인하고, 바뀌지 않은 곳의 확인은 유지된다.
        key = hashlib.sha256("\0".join((kind, where, reason, content)).encode()).hexdigest()[:16]
        if all(each["key"] != key for each in found):
            found.append({"key": key, "kind": kind, "where": where, "reason": reason, "slide_id": slide_id, "song_id": song_id})

    for name, missing, kind in (("설교 자료", "설교 자료가 아직 없습니다", "sermon"), ("송리스트", "송리스트가 아직 없습니다", "songs")):
        if not readings[kind]:
            add("empty", name, missing, "")
        for reading in readings[kind]:
            for line, reason in reading.unsure:
                add("unsure", name, f"{reason}: {line}", "")
            if reading.held_on and reading.held_on != held_on:
                add("unsure", name, f"원고에 적힌 날짜({reading.held_on.month}월 {reading.held_on.day}일)가 예배 날짜와 다릅니다", "")
    if (sermon := readings["sermon"]) and not (sermon[-1].title and sermon[-1].passage):
        add("unsure", "설교 자료", "본문이나 제목이 없습니다", "")
    for song in chosen:
        for reason in song["unsure"]:
            add("unsure", song["title"], reason, "", song_id=song["id"])
        if not (song["library_title"] or song["by_hand"] or song["lyrics"]):
            add("song", song["title"], "보관함의 곡을 연결하거나 가사를 등록해 주세요", "", song_id=song["id"])
        for number, text in enumerate(manuscript.split(song["lyrics"] or ""), start=1):
            _check_text(add, f"{song['title']} {number}장", text, style, song_id=song["id"])
    for slide in slides:
        where, body, slide_id = slide["name"], slide["body"], slide["id"]
        for reason in slide["unsure"]:
            add("unsure", where, reason, slide["source"], slide_id)
        if slide["video"]:
            add("video", where, "영상 대기. 방송반이 영상을 직접 넣어야 합니다", slide["source"], slide_id)
            continue
        if not body:
            add("empty", where, "빈 자료입니다. 자막을 만들지 않습니다", slide["source"], slide_id)
        if passage := manuscript.reference(body):
            reason = "교회가 쓰는 번역본과 같은지 확인해 주세요" if passage.known else "성경 책 이름을 다시 확인해 주세요"
            add("bible", where, f"{reason}: {passage.passage}", body, slide_id)
        if words := manuscript.added_words(slide["source"], body):
            add("added", where, f"원고에 없는 말이 있습니다: {', '.join(words)}", body, slide_id)
        for text in manuscript.split(body):
            _check_text(add, where, text, style, slide_id=slide_id)
    return found


def _check_text(add: Any, where: str, text: str, style: Captions, slide_id: int | None = None, song_id: int | None = None) -> None:
    shown = manuscript.plain(text)
    if len(shown) > style.long_chars:
        add("long", where, f"글이 깁니다({len(shown)}자). 빈 줄을 넣으면 두 장으로 나뉩니다", text, slide_id, song_id)
    if "<" in shown or ">" in shown:
        add("mark", where, "빨간 글씨 기호 < >의 짝이 맞지 않습니다", text, slide_id, song_id)
    if manuscript.looks_like_label(shown):
        add("label", where, "ProPresenter가 자막 대신 묶음 이름으로 읽는 줄이 있습니다", text, slide_id, song_id)
    if NAMES_HIDDEN in shown:
        add("name", where, "학생 정보가 있어 가렸습니다. 글을 고쳐 주세요", text, slide_id, song_id)


def check_off(conn: Conn, held_on: date, key: str, done: bool, me: Teacher, style: Captions) -> None:
    lock(conn, held_on)
    if not done:
        if conn.execute("delete from caption_checks where held_on = %s and key = %s", (held_on, key)).rowcount:
            conn.execute("update worship_weeks set confirmed_revision = null, verified_revision = null where held_on = %s", (held_on,))
        return
    week = view(conn, held_on, style)
    assert week is not None
    check = next((each for each in week["checks"] if each["key"] == key), None)
    if check is None:
        raise Refused("내용이 바뀌었습니다. 화면을 새로 열어 주세요.")
    if check["kind"] in ("song", "name"):
        raise Refused(check["reason"])
    conn.execute(
        "insert into caption_checks (held_on, key, done_by) values (%s, %s, %s) on conflict do nothing", (held_on, key, me.id)
    )
    conn.execute("update worship_weeks set touched = true where held_on = %s", (held_on,))


# 확인 완료와 글 파일


def confirm(conn: Conn, held_on: date, revision: int, me: Teacher, style: Captions) -> None:
    """사람이 본 판만 확인 완료로 바꾼다. 방송실이 연결되어 있으면 전달을 시작한다."""
    row = lock(conn, held_on)
    if row["revision"] != revision:
        raise Refused("그사이 내용이 바뀌었습니다. 바뀐 곳을 다시 확인해 주세요.")
    week = view(conn, held_on, style)
    assert week is not None
    if week["checks_left"]:
        raise Refused(f"확인할 곳이 {week['checks_left']}군데 남았습니다.")
    if not (week["songs"] or any(slide["body"] for slide in week["slides"])):
        raise Refused("자막으로 만들 내용이 없습니다.")
    conn.execute(
        "update worship_weeks set confirmed_revision = revision, confirmed_by = %s, confirmed_at = now() where held_on = %s",
        (me.id, held_on),
    )
    _write_files(conn, held_on)
    if studio.connected(conn):
        studio.request(conn, held_on, revision, me.id)


def confirmed(conn: Conn, held_on: date, style: Captions) -> Row:
    row, week = lock(conn, held_on), view(conn, held_on, style)
    if week is None or week["confirmed"] is None:
        raise Refused("사람이 '확인 완료'한 자막만 방송실로 보낼 수 있습니다.")
    return row


def send(conn: Conn, held_on: date, teacher_id: int | None, style: Captions) -> None:
    """방송실로 보내기. 사람이 확인 완료한 판만 가능하다."""
    week = confirmed(conn, held_on, style)
    if not studio.connected(conn):
        raise Refused("방송실 도우미가 연결되지 않았습니다. 글 파일을 내려받아 방송실에서 가져와 주세요.")
    studio.request(conn, held_on, week["revision"], teacher_id)


def approve_by_hand(conn: Conn, held_on: date, revision: int, me: Teacher, style: Captions) -> None:
    """방송실 도우미가 없을 때, 사람이 방송실 화면에서 직접 비교한 뒤 누른다."""
    if confirmed(conn, held_on, style)["revision"] != revision:
        raise Refused("그사이 내용이 바뀌었습니다. 바뀐 곳을 다시 확인해 주세요.")
    conn.execute(
        "update worship_weeks set verified_revision = revision, verified_by = %s, verified_at = now() where held_on = %s", (me.id, held_on)
    )


def _write_files(conn: Conn, held_on: date) -> None:
    for _, base, slides in _contents(conn, held_on):
        conn.execute(
            """insert into caption_files (held_on, base, edition, body)
               select %(day)s, %(base)s, coalesce(max(edition), 0) + 1, %(body)s from caption_files where held_on = %(day)s and base = %(base)s
               having not coalesce(bool_or(body = %(body)s), false)""",
            {"day": held_on, "base": base, "body": "\n\n".join(slides)},
        )


def _contents(conn: Conn, held_on: date) -> list[tuple[int | None, str, list[str]]]:
    """(곡 번호, 파일 이름, 장마다의 글). 말씀은 곡 번호가 없다. 빨간 글씨 기호는 뺀다."""
    found: list[tuple[int | None, str, list[str]]] = []
    for song in conn.execute(
        "select id, title, lyrics from worship_songs where held_on = %s and lyrics is not null order by place", (held_on,)
    ).fetchall():
        found.append((song["id"], _song_file(conn, held_on, song["title"]), manuscript.split(song["lyrics"])))
    bodies = conn.execute("select body from caption_slides where held_on = %s and not video order by place", (held_on,)).fetchall()
    if sermon := [slide for row in bodies for slide in manuscript.split(manuscript.plain(row["body"]))]:
        found.append((None, f"{held_on} 말씀", sermon))
    return found


def _song_file(conn: Conn, held_on: date, title: str) -> str:
    """보관함에 같은 이름이 이미 있으면 날짜를 붙여 구분한다. 한 번 정한 이름은 그 주 동안 유지한다."""
    plain = _NOT_IN_FILE_NAMES.sub(" ", title).strip(" .") or "찬양"
    names = [plain, f"{held_on} {plain}"]
    used = conn.execute("select base from caption_files where held_on = %s and base = any(%s) limit 1", (held_on, names)).fetchone()
    if used:
        return str(used["base"])
    taken = conn.execute("select 1 from studio_library where title = %s", (plain,)).fetchone()
    return names[1] if taken else names[0]


def files(conn: Conn, held_on: date) -> list[dict[str, Any]]:
    """확인 완료한 판의 글 파일. title은 ProPresenter에서 찾을 이름이다."""
    found: list[dict[str, Any]] = []
    for song_id, base, slides in _contents(conn, held_on):
        body = "\n\n".join(slides)
        row = conn.execute(
            "select edition from caption_files where held_on = %s and base = %s and body = %s", (held_on, base, body)
        ).fetchone()
        assert row is not None
        title = base if row["edition"] == 1 else f"{base} {row['edition']}판"
        same = next((each for each in found if each["title"] == title), None)
        if same is None:
            same = {"title": title, "name": f"{title}.txt", "slides": slides, "text": body + "\n", "songs": []}
            found.append(same)
        same["songs"].append(song_id)
    return found


def playlist(conn: Conn, held_on: date, ministry: str, made: list[dict[str, Any]], results: list[dict[str, Any]]) -> dict[str, Any]:
    """만들 재생 목록. 찬양을 순서대로 넣고 말씀을 마지막에 넣는다. 직접 확인한 곡은 제목 줄(uuid 없음)로 자리만 만든다."""
    uuids = {song: (file["title"], result["uuid"]) for file, result in zip(made, results, strict=True) for song in file["songs"]}
    items = []
    for song in conn.execute(
        """select s.id, s.title, s.library_uuid, l.title as library_title from worship_songs s
           left join studio_library l on l.uuid = s.library_uuid where s.held_on = %s order by s.place""",
        (held_on,),
    ).fetchall():
        title, uuid = uuids.get(song["id"], (song["library_title"] or song["title"], song["library_uuid"]))
        items.append({"title": title, "uuid": uuid})
    if None in uuids:
        items.append({"title": uuids[None][0], "uuid": uuids[None][1]})
    return {"name": f"{held_on} {ministry}", "items": items}


def export(conn: Conn, held_on: date, style: Captions) -> dict[str, Any]:
    confirmed(conn, held_on, style)
    slides = conn.execute("select name, body, video from caption_slides where held_on = %s order by place", (held_on,)).fetchall()
    return {
        "files": [{"name": file["name"], "slides": len(file["slides"]), "text": file["text"]} for file in files(conn, held_on)],
        # https://support.renewedvision.com/hc/en-us/articles/360011789393
        "import_settings": {"delimiter": "Paragraph Break", "per_slide": 1, "template": style.template or None},
        "red": {
            "reason": "글 파일에는 글자색이 없습니다. 방송반이 아래 구절을 ProPresenter에서 빨간색으로 바꿔 주세요.",
            "slides": [{"name": row["name"], "words": words} for row in slides if (words := manuscript.red(row["body"]))],
        },
        "videos": [row["name"] for row in slides if row["video"]],
    }


def weeks(conn: Conn, style: Captions, today: date) -> list[dict[str, Any]]:
    rows = conn.execute("select held_on from worship_weeks where held_on >= %s order by held_on desc", (today - timedelta(days=90),))
    found = []
    for row in rows.fetchall():
        week = view(conn, row["held_on"], style)
        assert week is not None
        found.append(
            {name: week[name] for name in ("held_on", "state", "title", "checks_left", "ready")}
            | {"confirmed": week["confirmed"] is not None, "slides": len(week["slides"]), "songs": len(week["songs"])}
        )
    return found
