"""음향 도우미. 장면과 볼륨을 제안하고, 사람이 승인한 조절 하나만 방송실 도우미에 넘긴다.

안전 규칙은 여기와 방송실 도우미(studio/sound.py)가 각각 확인한다.
- 전체 볼륨, 마이크 전원, 스피커 설정은 이름을 붙일 자리도 없다. 채널 볼륨만 있다.
- 한 번에 1dB, 예배를 시작한 때의 볼륨에서 위아래 3dB까지만 조절한다.
- 콘솔을 손으로 만진 채널과 결과를 알 수 없는 채널은 그날 다시 조절하지 않는다.
- 승인은 몇 초 동안만 유효하다. 연결이 끊긴 사이의 승인은 버린다.
- 콘솔 설정 백업 기록이 없으면 적용할 수 없다.
"""

import math
from datetime import date, datetime, timedelta
from typing import Annotated, Any

from pydantic import Field

from app.auth import Teacher
from app.config import Short
from app.db import Conn, Row
from app.forms import Form, Refused

STEP_DB, SPAN_DB = 1.0, 3.0
TOUCH_DB = 0.1
"""이보다 많이 달라지면 사람이 만진 것으로 본다."""
MISS_DB = 0.5
"""적용한 뒤 읽은 볼륨이 이보다 많이 다르면 조절을 멈춘다."""
EPS = 0.01
QUIET_DB = 15.0
"""목표보다 이만큼 작으면 말하지 않는 것으로 보고 키우지 않는다. 쉬는 마이크를 키우면 하울링이 생길 수 있다."""
LINK_FRESH = timedelta(seconds=10)
LEVEL_FRESH = timedelta(seconds=60)
APPROVAL_VALID = timedelta(seconds=10)
SERVICE_HOURS = timedelta(hours=4)

UNCHECKED = "실제 콘솔로 확인하지 않음"
STAGES = (
    {"stage": 1, "name": "콘솔 자동 믹스 안내", "available": True, "note": "콘솔에서 직접 설정"},
    {"stage": 2, "name": "음향 장면 제안", "available": True, "note": "전환은 사람이 콘솔에서 실행"},
    {"stage": 3, "name": "볼륨 조절 제안", "available": True, "note": "승인한 조절만 적용"},
    {"stage": 4, "name": "제한된 자동 조절", "available": False, "note": "음향 담당자의 시험 네 번과 승인 뒤 사용"},
)
GUIDES = (
    {
        "console": "Allen & Heath SQ",
        "url": "https://support.allen-heath.com/hc/en-gb/articles/45947145797265-SQ-Automatic-Microphone-Mixer-AMM",
        "steps": ["Utility 화면의 AMM 탭 열기", "Input Assign에서 말하는 마이크만 AMM 칸에 배치", "Overview에서 채널마다 우선순위 조절"],
        "caution": "말소리 전용입니다. 악기에는 사용하지 않습니다. 채널의 소리를 먼저 맞춘 뒤 배치합니다.",
    },
    {
        "console": "Yamaha DM7",
        "url": "https://manual.yamaha.com/pa/mixers/dm7/rm/en-US/10028760075.html",
        "steps": ["AUTOMIXER 화면 열기", "말하는 마이크를 같은 그룹(a부터 e)으로 지정"],
        "caution": "OVERRIDE와 MUTE 버튼은 그룹의 모든 마이크에 영향을 줍니다. 예배 전에 동작을 확인합니다.",
    },
)
"""공식 문서를 2026-12-30에 확인한 기종만 넣는다."""

Decibel = Annotated[float, Field(ge=-150, le=30, allow_inf_nan=False)]


class Fader(Form):
    number: Annotated[int, Field(ge=1, le=128)]
    fader_db: Decibel
    level_db: Decibel | None = None


class Done(Form):
    id: int
    fader_db: Decibel | None = None
    problem: Annotated[str, Field(max_length=300)] | None = None


class Report(Form):
    """방송실 도우미가 약 1초마다 보내는 상태."""

    console: Short | None = None
    checked: bool = False
    connected: bool
    problem: Annotated[str, Field(max_length=300)] | None = None
    faders: Annotated[list[Fader], Field(max_length=128)] = []
    touched: Annotated[list[int], Field(max_length=128)] = []
    done: Annotated[list[Done], Field(max_length=50)] = []


# 준비


def scenes(conn: Conn) -> list[Row]:
    return conn.execute("select place, part, name from sound_scenes order by place").fetchall()


def save_scenes(conn: Conn, given: list[tuple[str, str]]) -> None:
    hold(conn)
    conn.execute("delete from sound_scenes")
    for place, (part, name) in enumerate(given, start=1):
        conn.execute("insert into sound_scenes values (%s, %s, %s)", (place, part, name))


def last_backup(conn: Conn) -> Row | None:
    return conn.execute(
        """select b.id, b.made_on, b.kept_at, b.restored_on, t.name as teacher
           from sound_backups b join teachers t on t.id = b.teacher_id order by b.made_on desc, b.id desc limit 1"""
    ).fetchone()


def switch(conn: Conn, place: int, me: Teacher, today: date) -> None:
    """사람이 콘솔에서 전환한 장면을 표시한다. 콘솔에는 아무것도 보내지 않는다."""
    done = conn.execute(
        "insert into sound_switches (held_on, place, name, teacher_id) select %s, place, name, %s from sound_scenes where place = %s",
        (today, me.id, place),
    )
    if done.rowcount == 0:
        raise Refused("장면 목록이 바뀌었습니다. 화면을 새로 열어 주세요.")


# 예배와 조절


def hold(conn: Conn) -> None:
    """승인, 도우미의 상태, 시작과 정지가 섞이지 않도록 차례로 처리한다."""
    conn.execute("select pg_advisory_xact_lock(7361)")


def begin(conn: Conn, me: Teacher, now: datetime) -> None:
    """지금 볼륨을 기준으로 삼는다. 같은 날 다시 시작하면 처음 기준과 중지한 채널을 그대로 쓴다."""
    hold(conn)
    if link(conn, now) is None:
        raise Refused("음향 콘솔이 연결되지 않았습니다. 방송실 도우미를 확인해 주세요.")
    conn.execute(
        """insert into sound_services (held_on, started_at, started_by) values (%s, %s, %s)
           on conflict (held_on) do update set started_at = excluded.started_at, ended_at = null""",
        (now.date(), now, me.id),
    )
    conn.execute(
        """insert into sound_service_channels (held_on, number, base_db)
           select %s, number, fader_db from sound_channels where fader_db is not null on conflict do nothing""",
        (now.date(),),
    )


def stop(conn: Conn, now: datetime) -> None:
    """정지 버튼. 콘솔은 현재 볼륨을 유지하고, 아직 넘기지 않은 승인은 버린다."""
    hold(conn)
    conn.execute("update sound_services set ended_at = %s where ended_at is null", (now,))
    conn.execute("update sound_moves set state = 'expired' where state = 'approved'")


def service(conn: Conn, now: datetime) -> Row | None:
    return conn.execute(
        "select held_on, started_at from sound_services where held_on = %s and ended_at is null and started_at > %s",
        (now.date(), now - SERVICE_HOURS),
    ).fetchone()


def link(conn: Conn, now: datetime) -> Row | None:
    """지금 콘솔까지 연결된 도우미."""
    return conn.execute("select * from sound_links where connected and seen_at > %s order by seen_at desc limit 1", (now - LINK_FRESH,)).fetchone()


WAITING = "m.state = 'approved' and m.approved_at >= %(fresh)s"
"""아직 유효한 승인. 도우미가 조용해져 만료로 바꾸지 못했어도 시간이 지나면 만료로 본다."""


def channels(conn: Conn, now: datetime) -> list[Row]:
    """채널마다의 상태와 제안."""
    running, linked = service(conn, now), link(conn, now)
    rows = conn.execute(
        f"""select c.id, c.number, c.name, c.target_db, c.level_db, c.level_at, c.fader_db, s.base_db, s.stopped_at, s.reason,
                  exists (select 1 from sound_moves m where m.number = c.number and (m.state = 'sent' or {WAITING})) as moving
           from sound_channels c left join sound_service_channels s on s.number = c.number and s.held_on = %(day)s order by c.number""",
        {"day": now.date(), "fresh": now - APPROVAL_VALID},
    ).fetchall()
    for row in rows:
        row["change_db"], row["note"] = _suggest(row, running is not None, linked is not None, now)
    return rows


def _suggest(row: Row, running: bool, linked: bool, now: datetime) -> tuple[float | None, str]:
    """조절량과 설명. 제안하지 않으면 None과 이유."""
    if row["target_db"] is None:
        return None, "목표 크기 없음"
    if row["stopped_at"]:
        return None, f"조절 중지: {row['reason']}"
    if not linked:
        return None, "콘솔 연결 없음"
    if not running:
        return None, "볼륨 조절 제안을 시작하기 전"
    if row["base_db"] is None or row["fader_db"] is None:
        return None, "예배를 시작할 때 볼륨을 읽지 못한 채널"
    if row["moving"]:
        return None, "조절하는 중"
    if row["level_db"] is None or row["level_at"] < now - LEVEL_FRESH:
        return None, "콘솔에 보이는 소리 크기 입력 필요"
    gap = row["target_db"] - row["level_db"]
    if gap > QUIET_DB:
        return None, "말소리 없음"
    if abs(gap) < STEP_DB:
        return None, "목표와 비슷함"
    low, high = row["base_db"] - SPAN_DB - row["fader_db"], row["base_db"] + SPAN_DB - row["fader_db"]
    room = max(low, min(high, STEP_DB if gap > 0 else -STEP_DB))
    change = math.trunc(room * 10 + math.copysign(EPS, room)) / 10
    if abs(change) > STEP_DB:
        return None, f"예배를 시작할 때보다 {SPAN_DB:g}dB 넘게 달라진 채널"
    if change * gap <= 0 or abs(change) < 0.1:
        return None, f"오늘 조절할 수 있는 {SPAN_DB:g}dB를 모두 사용함"
    return change, f"목표보다 {abs(gap):.1f}dB {'작음' if gap > 0 else '큼'}"


def approve(conn: Conn, channel_id: int, change_db: float, me: Teacher, now: datetime) -> int:
    """화면에 보인 제안 하나를 승인한다."""
    hold(conn)
    if last_backup(conn) is None:
        raise Refused("콘솔 설정 백업 기록이 없어 적용할 수 없습니다. 콘솔에서 백업한 뒤 기록해 주세요.")
    if abs(change_db) > STEP_DB + EPS:
        raise Refused(f"한 번에 {STEP_DB:g}dB까지만 조절할 수 있습니다.")
    row = next((each for each in channels(conn, now) if each["id"] == channel_id), None)
    if row is None:
        raise Refused("채널을 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    if row["change_db"] is None:
        raise Refused(f"지금은 조절할 수 없습니다. {row['note']}")
    if abs(row["change_db"] - change_db) > EPS:
        raise Refused("그사이 제안이 바뀌었습니다. 새 제안을 확인해 주세요.")
    target = row["fader_db"] + change_db
    if abs(target - row["base_db"]) > SPAN_DB + EPS:
        raise Refused(f"예배를 시작할 때의 볼륨에서 위아래 {SPAN_DB:g}dB까지만 조절할 수 있습니다.")
    made = conn.execute(
        """insert into sound_moves (held_on, number, from_db, to_db, approved_by, approved_at)
           values (%s, %s, %s, %s, %s, %s) returning id""",
        (now.date(), row["number"], row["fader_db"], target, me.id, now),
    ).fetchone()
    assert made is not None
    return int(made["id"])


def report(conn: Conn, studio_id: int, given: Report, now: datetime) -> dict[str, Any]:
    """도우미의 상태를 반영하고, 지금 실행할 조절이 있으면 하나만 넘긴다. 한 번 넘긴 조절은 다시 넘기지 않는다."""
    hold(conn)
    linked = link(conn, now)
    if linked is not None and linked["studio_id"] != studio_id:
        raise Refused("다른 방송실 도우미가 이미 음향 콘솔에 연결되어 있습니다.")
    conn.execute(
        """insert into sound_links values (%(id)s, %(console)s, %(checked)s, %(connected)s, %(problem)s, %(now)s)
           on conflict (studio_id) do update set console = excluded.console, checked = excluded.checked,
             connected = excluded.connected, problem = excluded.problem, seen_at = excluded.seen_at""",
        {"id": studio_id, **given.model_dump(include={"console", "checked", "connected", "problem"}), "now": now},
    )
    _settle(conn, given.done, now)
    for number in given.touched:
        _stop_channel(conn, number, "콘솔에서 직접 조절", now)
    if given.connected:
        _read(conn, given.faders, now)
    conn.execute(
        "update sound_moves set state = 'expired' where state = 'approved' and (not %s or approved_at < %s)",
        (given.connected, now - APPROVAL_VALID),
    )
    running = service(conn, now)
    numbers = [row["number"] for row in conn.execute("select number from sound_channels order by number")]
    return {
        "channels": numbers,
        "service": running["held_on"] if running else None,
        "move": _next_move(conn, now) if running and given.connected else None,
    }


def _settle(conn: Conn, done: list[Done], now: datetime) -> None:
    for result in done:
        move = conn.execute("select number, to_db from sound_moves where id = %s and state = 'sent'", (result.id,)).fetchone()
        if move is None:
            continue
        problem = result.problem
        if problem is None and (result.fader_db is None or abs(result.fader_db - move["to_db"]) > MISS_DB):
            problem = "적용한 볼륨이 승인한 볼륨과 다름"
        conn.execute(
            "update sound_moves set state = %s, problem = %s where id = %s", ("refused" if problem else "applied", problem, result.id)
        )
        if problem:
            _stop_channel(conn, move["number"], problem, now)
        else:
            # 볼륨이 바뀌었으므로 소리 크기는 다시 재야 한다.
            conn.execute(
                "update sound_channels set fader_db = %s, level_db = null, level_at = null where number = %s", (result.fader_db, move["number"])
            )
    for lost in conn.execute("update sound_moves set state = 'unknown' where state = 'sent' returning number").fetchall():
        _stop_channel(conn, lost["number"], "조절 결과를 알 수 없음", now)


def _read(conn: Conn, faders: list[Fader], now: datetime) -> None:
    before = {row["number"]: row["fader_db"] for row in conn.execute("select number, fader_db from sound_channels")}
    for fader in faders:
        if (last := before.get(fader.number)) is not None and abs(fader.fader_db - last) > TOUCH_DB:
            _stop_channel(conn, fader.number, "콘솔에서 직접 조절", now)
        conn.execute("update sound_channels set fader_db = %s where number = %s", (fader.fader_db, fader.number))
        if fader.level_db is not None:
            conn.execute("update sound_channels set level_db = %s, level_at = %s where number = %s", (fader.level_db, now, fader.number))
    conn.execute("update sound_channels set fader_db = null where number <> all(%s)", ([fader.number for fader in faders],))


def _stop_channel(conn: Conn, number: int, reason: str, now: datetime) -> None:
    """예배를 진행하는 중에만 중지한다. 예배 전에 소리를 맞추는 것은 중지 이유가 아니다."""
    if service(conn, now) is None:
        return
    conn.execute(
        "update sound_service_channels set stopped_at = %s, reason = %s where held_on = %s and number = %s and stopped_at is null",
        (now, reason, now.date(), number),
    )
    conn.execute("update sound_moves set state = 'expired' where state = 'approved' and number = %s", (number,))


def _next_move(conn: Conn, now: datetime) -> Row | None:
    return conn.execute(
        """update sound_moves set state = 'sent' where id = (
             select m.id from sound_moves m join sound_service_channels s using (held_on, number) join sound_channels c using (number)
             where m.held_on = %s and m.state = 'approved' and s.stopped_at is null
               and abs(c.fader_db - m.from_db) <= %s and abs(m.to_db - s.base_db) <= %s order by m.id limit 1)
           returning id, number, from_db, to_db,
             (select base_db from sound_service_channels s where s.held_on = sound_moves.held_on and s.number = sound_moves.number) as base_db""",
        (now.date(), TOUCH_DB, SPAN_DB + EPS),
    ).fetchone()


def for_screen(conn: Conn, now: datetime) -> dict[str, Any]:
    known = conn.execute("select console, checked, connected, problem, seen_at from sound_links order by seen_at desc limit 1").fetchone()
    running, planned = service(conn, now), scenes(conn)
    switched = conn.execute(
        "select place, name, switched_at from sound_switches where held_on = %s order by id desc limit 1", (now.date(),)
    ).fetchone()
    after = switched["place"] if switched else 0
    if known:
        known["connected"] = link(conn, now) is not None
        known["notice"] = None if known.pop("checked") else UNCHECKED
    return {
        "stages": STAGES,
        "guides": GUIDES,
        "console": known,
        "backup": last_backup(conn),
        "scenes": planned,
        "scene": switched,
        "next_scene": next((scene for scene in planned if scene["place"] > after), None),
        "service": running,
        "channels": channels(conn, now),
        "limits": {"step_db": STEP_DB, "span_db": SPAN_DB},
        "moves": conn.execute(
            f"""select m.id, m.number, m.from_db, m.to_db, m.problem, m.approved_at, t.name as teacher,
                      case when m.state = 'approved' and not ({WAITING}) then 'expired' else m.state end as state
               from sound_moves m join teachers t on t.id = m.approved_by where m.held_on = %(day)s order by m.id desc limit 30""",
            {"day": now.date(), "fresh": now - APPROVAL_VALID},
        ).fetchall(),
    }
