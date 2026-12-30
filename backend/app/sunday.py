"""주일 준비판. 이번 주일의 자막, 찬양, 순서, 태블릿이 준비됐는지와 다음에 할 일 한 가지."""

from datetime import date, datetime, timedelta
from typing import Any

from app import captions, devices, duties, sound, todos
from app.config import Church
from app.db import Conn
from app.folders import SUNDAY, upcoming_sunday

SATURDAY = 5
TABLET_DAYS = 7


def board(conn: Conn, church: Church, now: datetime) -> dict[str, Any]:
    held_on = upcoming_sunday(now.date())
    week = captions.view(conn, held_on, church.captions)
    items = [_captions(week, held_on), _songs(week, held_on), _order(conn, held_on), _tablets(conn, now)]
    if "sound" in church.modules:
        items.append(_sound(conn))
    waiting = next((item for item in items if not item["ready"]), None)
    return {
        "held_on": held_on,
        "ready": waiting is None,
        "items": items,
        "next": {"title": waiting["todo"], "href": waiting["href"]} if waiting else None,
    }


def remind(conn: Conn, church: Church, now: datetime) -> None:
    """토요일에 준비가 끝나지 않았으면 방송반의 할 일에 올린다. 방송반이 없으면 관리자에게 보낸다."""
    found = board(conn, church, now)
    late = now.weekday() in (SATURDAY, SUNDAY) and found["held_on"] >= now.date() and not found["ready"]
    crew = conn.execute(
        "select 1 from teacher_roles r join teachers t on t.id = r.teacher_id where r.role = 'broadcast' and t.active"
    ).fetchone()
    title = f"주일 준비: {found['next']['title']}" if found["next"] else ""
    # 지난 주일의 일은 더 볼 필요가 없다.
    conn.execute("delete from todos where key like 'sunday:%%' and key <> %s", (f"sunday:{found['held_on']}",))
    todos.keep(conn, late, f"sunday:{found['held_on']}", "예배", title, "#/captions", "broadcast" if crew else "admin")


def _item(kind: str, name: str, ready: bool, detail: str, todo: str, href: str) -> dict[str, Any]:
    return {"kind": kind, "name": name, "ready": ready, "detail": detail, "todo": None if ready else todo, "href": href}


def _captions(week: dict[str, Any] | None, held_on: date) -> dict[str, Any]:
    if week is None:
        ready, detail, todo = False, "원고 없음", "원고 등록"
    elif week["state"] == "ready":
        ready, detail, todo = True, f"{len(week['slides'])}장, 방송 준비 완료", ""
    elif week["confirmed"]:
        ready, detail, todo = False, "확인 완료, 방송실 전달 전", "방송실 자막 확인"
    elif week["checks_left"]:
        ready, detail, todo = False, f"확인할 곳 {week['checks_left']}군데", "자막 확인"
    else:
        ready, detail, todo = False, "확인 완료 전", "자막 확인 완료"
    return _item("captions", "자막", ready, detail, todo, f"#/captions/{held_on}")


def _songs(week: dict[str, Any] | None, held_on: date) -> dict[str, Any]:
    songs = week["songs"] if week else []
    missing = sum(song["how"] == "missing" for song in songs)
    detail = "송리스트 없음" if not songs else f"{len(songs)}곡 중 {missing}곡 연결 전" if missing else f"{len(songs)}곡 연결 완료"
    return _item("songs", "찬양", bool(songs) and not missing, detail, "찬양 연결" if songs else "송리스트 등록", f"#/captions/{held_on}")


def _order(conn: Conn, held_on: date) -> dict[str, Any]:
    duties.fill(conn, held_on)
    rows = [row for row in duties.coming(conn, held_on) if row["held_on"] == held_on]
    empty = [label for kind, label in duties.LABELS.items() if all(row["kind"] != kind for row in rows)]
    swaps = [duties.LABELS[row["kind"]] for row in rows if row["swap_wanted"]]
    if empty:
        detail, todo = f"담당 없음: {', '.join(empty)}", "예배 순서 담당 등록"
    elif swaps:
        detail, todo = f"교체 요청: {', '.join(swaps)}", "예배 순서 교체 확인"
    else:
        detail, todo = ", ".join(f"{duties.LABELS[row['kind']]} {row['teacher']}" for row in rows), ""
    return _item("order", "예배 순서", not empty and not swaps, detail, todo, "#/worship")


def _sound(conn: Conn) -> dict[str, Any]:
    scenes, backup = len(sound.scenes(conn)), sound.last_backup(conn)
    if not scenes:
        detail, todo = "음향 장면 없음", "음향 장면 등록"
    elif backup is None:
        detail, todo = "콘솔 설정 백업 기록 없음", "콘솔 설정 백업"
    else:
        detail, todo = f"장면 {scenes}개, 콘솔 백업 {backup['made_on'].month}월 {backup['made_on'].day}일", ""
    return _item("sound", "음향", bool(scenes and backup), detail, todo, "#/sound")


def _tablets(conn: Conn, now: datetime) -> dict[str, Any]:
    """등록한 태블릿이 없으면 선생님 기기를 쓰는 교회이므로 준비된 것으로 본다."""
    rows = devices.connected(conn)
    quiet = [row["name"] for row in rows if not row["seen_at"] or row["seen_at"] < now - timedelta(days=TABLET_DAYS)]
    detail = f"{TABLET_DAYS}일 안에 접속하지 않음: {', '.join(quiet)}" if quiet else f"{len(rows)}대 접속 확인" if rows else "등록한 태블릿 없음"
    return _item("tablets", "태블릿", not quiet, detail, "태블릿 접속 확인", "#/teachers/tablets")
