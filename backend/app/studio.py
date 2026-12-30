"""방송실 도우미: 등록, ProPresenter 보관함의 제목, 전달과 비교.

도우미가 업무 서버로 먼저 접속해 일감을 가져간다. 서버에서 방송실로 접속하지 않는다.
화면 넘기기와 삭제는 일감의 종류에 없다.
"""

import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from psycopg.types.json import Jsonb

from app import auth, manuscript
from app.db import Conn, Row
from app.devices import CODE_MINUTES
from app.folders import SUNDAY

GUESSES = ":studio-code"
"""등록 번호를 틀린 횟수를 세는 이름."""
SILENT = timedelta(minutes=5)
"""이만큼 소식이 없으면 꺼진 것으로 표시한다."""


# 등록


def add(conn: Conn, name: str) -> int:
    row = conn.execute("insert into studios (name) values (%s) returning id", (name,)).fetchone()
    assert row is not None
    return int(row["id"])


def new_code(conn: Conn, studio_id: int) -> str | None:
    code = f"{secrets.randbelow(10**8):08}"
    changed = conn.execute(
        "update studios set code_hash = %s, code_expires_at = now() + make_interval(mins => %s) where id = %s",
        (auth.digest(code), CODE_MINUTES, studio_id),
    )
    return code if changed.rowcount else None


def register(conn: Conn, code: str, address: str) -> str:
    """성공하면 도우미가 보관할 토큰을 돌려준다. 실패 기록은 호출한 쪽에서 커밋해야 한다. 번호는 화면처럼 띄어 적어도 된다."""
    auth.check_guesses(conn, GUESSES, address)
    token = secrets.token_urlsafe(32)
    changed = conn.execute(
        """update studios set token_hash = %s, code_hash = null, code_expires_at = null
           where code_hash = %s and code_expires_at > now()""",
        (auth.digest(token), auth.digest("".join(code.split()))),
    )
    if changed.rowcount == 0:
        auth.count_guess(conn, GUESSES, address)
        raise auth.LoginRefused("등록 번호가 맞지 않거나 시간이 지났습니다. 새 번호를 받아 다시 입력해 주세요.")
    return token


def who_is(conn: Conn, token: str) -> int | None:
    row = conn.execute("update studios set seen_at = now() where token_hash = %s returning id", (auth.digest(token),)).fetchone()
    return int(row["id"]) if row else None


def listed(conn: Conn) -> list[Row]:
    return conn.execute(
        """select id, name, token_hash is not null as connected, coalesce(seen_at > now() - %s, false) as online,
                  seen_at, propresenter, problem, library_at from studios order by id""",
        (SILENT,),
    ).fetchall()


def connected(conn: Conn) -> bool:
    return conn.execute("select 1 from studios where token_hash is not null").fetchone() is not None


def summary(conn: Conn) -> Row:
    """방송반도 보는 연결 상태. 도우미가 여러 대면 가장 최근에 접속한 때를 쓴다."""
    row = conn.execute(
        """select count(token_hash) > 0 as connected, coalesce(max(seen_at) > now() - %s, false) as online,
                  max(seen_at) as seen_at, max(library_at) as library_at, (select count(*)::int from studio_library) as library_songs
           from studios""",
        (SILENT,),
    ).fetchone()
    assert row is not None
    return row


# 보관함과 재생 목록


@dataclass(frozen=True)
class Title:
    uuid: str
    title: str
    library: str


def report(
    conn: Conn, studio_id: int, propresenter: str | None, problem: str | None, playlist: dict[str, Any] | None, titles: list[Title] | None
) -> None:
    """도우미의 상태. titles가 None이면 보관함은 지난번과 같다."""
    conn.execute(
        "update studios set propresenter = %s, problem = %s, playlist = %s where id = %s",
        (propresenter, problem, Jsonb(playlist) if playlist else None, studio_id),
    )
    if titles is None:
        return
    conn.execute("select pg_advisory_xact_lock(7316)")
    conn.execute("delete from studio_library")
    with conn.cursor() as cursor:
        cursor.executemany(
            "insert into studio_library values (%s, %s, %s) on conflict do nothing",
            [(item.uuid, manuscript.tidy(item.title), item.library) for item in titles],
        )
    conn.execute("update studios set library_at = now() where id = %s", (studio_id,))


# 전달


def pause_ends(now: datetime, starts_at: time, minutes: int) -> datetime | None:
    """주일 오전 9시부터 예배가 끝날 때까지는 자동 전달을 멈춘다. 멈춘 동안이면 끝나는 시각."""
    if now.weekday() != SUNDAY:
        return None
    begins = now.replace(hour=9, minute=0, second=0, microsecond=0)
    ends = datetime.combine(now.date(), starts_at, now.tzinfo) + timedelta(minutes=minutes)
    return ends if begins <= now < ends else None


def request(conn: Conn, held_on: date, revision: int, teacher_id: int | None) -> None:
    """이미 끝난 전달도 처음부터 다시 검사한다."""
    conn.execute(
        """insert into deliveries (held_on, revision, requested_by) values (%s, %s, %s)
           on conflict (held_on, revision) do update set requested_by = excluded.requested_by, requested_at = now(),
             checked_at = null, result = null, playlist = null, playlist_problem = null, finished_at = null""",
        (held_on, revision, teacher_id),
    )


def next_delivery(conn: Conn, now: datetime) -> Row | None:
    """지금 판이 확인 완료된 전달 가운데 가장 가까운 주일. 오늘 예배가 시작된 뒤에는 오늘 것을 보내지 않는다."""
    first = now.date() + timedelta(days=now.weekday() == SUNDAY and now.hour >= 9)
    return conn.execute(
        """select d.held_on, d.revision from deliveries d join worship_weeks w using (held_on, revision)
           where w.confirmed_revision = w.revision and d.finished_at is null and d.held_on >= %s order by d.held_on limit 1""",
        (first,),
    ).fetchone()


def current(conn: Conn, held_on: date, revision: int) -> bool:
    """도우미가 일하는 사이에 원고가 바뀌지 않았는지."""
    return (
        conn.execute(
            """select 1 from deliveries d join worship_weeks w using (held_on, revision)
               where held_on = %s and revision = %s and w.confirmed_revision = w.revision for update of w""",
            (held_on, revision),
        ).fetchone()
        is not None
    )


def delivery(conn: Conn, held_on: date, revision: int) -> Row | None:
    return conn.execute(
        """select requested_at, checked_at, result, playlist, playlist_problem, finished_at
           from deliveries where held_on = %s and revision = %s""",
        (held_on, revision),
    ).fetchone()


def differences(expected: list[str], found: list[str]) -> list[dict[str, Any]]:
    """장마다 글자를 비교한다. 줄바꿈 문자의 종류와 맥의 자모 분리만 같은 것으로 본다."""
    wrong = []
    for place in range(max(len(expected), len(found))):
        wanted = expected[place] if place < len(expected) else None
        read = manuscript.tidy(found[place]) if place < len(found) else None
        if wanted != read:
            wrong.append({"slide": place + 1, "expected": wanted, "found": read})
    return wrong


def compare(files: list[dict[str, Any]], found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """파일마다의 결과. 같은 이름의 자막이 여럿이면 글자가 같은 것을 고른다."""
    results = []
    for file in files:
        read = [
            (differences(file["slides"], each["slides"]), each)
            for each in found
            if manuscript.tidy(each["title"]).removesuffix(".txt") == file["title"]
        ]
        wrong, best = min(read, key=lambda pair: len(pair[0]), default=([], None))
        results.append(
            {
                "title": file["title"],
                "state": "missing" if best is None else "different" if wrong else "same",
                "uuid": best["uuid"] if best else None,
                "slides": len(file["slides"]),
                "slides_found": len(best["slides"]) if best else 0,
                "differences": wrong,
            }
        )
    return results


def record(conn: Conn, held_on: date, revision: int, results: list[dict[str, Any]]) -> bool:
    """비교한 결과를 남긴다. 모두 같으면 방송 준비 완료."""
    conn.execute(
        "update deliveries set checked_at = now(), result = %s where held_on = %s and revision = %s", (Jsonb(results), held_on, revision)
    )
    same = all(result["state"] == "same" for result in results)
    # 다시 검사했을 때 달라져 있으면 준비 완료도 취소된다. 사람이 직접 확인한 것은 그대로 둔다.
    conn.execute(
        """update worship_weeks set verified_revision = case when %(same)s then revision end, verified_by = null, verified_at = now()
           where held_on = %(day)s and revision = %(revision)s and (%(same)s or verified_by is null)""",
        {"same": same, "day": held_on, "revision": revision},
    )
    return same


def finish(conn: Conn, held_on: date, revision: int, name: str | None, problem: str | None) -> None:
    conn.execute(
        "update deliveries set playlist = %s, playlist_problem = %s, finished_at = now() where held_on = %s and revision = %s",
        (name, problem, held_on, revision),
    )
