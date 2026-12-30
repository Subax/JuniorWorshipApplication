"""태블릿의 공용 비밀번호. 아이들 화면에서 선생님 화면으로 돌아오거나 인원 확인을 열 때, 개인 비밀번호 대신 쓰는 숫자이다.

숫자 몇 자리는 짐작하기 쉬우므로 로그인에는 쓰지 못하고, 이미 선생님이 연 기기에서만 받는다.
많이 틀리면 그 기기를, 여러 기기에서 틀리면 모든 기기를 잠근다. 잠긴 동안에도 개인 비밀번호로는 돌아올 수 있다.
실패한 횟수는 호출한 쪽에서 커밋해야 한다.
"""

import logging
import re
from typing import Annotated, Any, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app import auth, todos
from app.auth import LOCK_MINUTES, MAX_FAILURES, LoginRefused
from app.db import Conn

log = logging.getLogger(__name__)

FORMAT = r"^[0-9]{4,8}$"
Pin = Annotated[str, StringConstraints(pattern=FORMAT)]
ALL_FAILURES, ALL_MINUTES = 20, 60
"""모든 기기를 합쳐 이 시간 동안 이만큼 틀리면 잠근다."""


class Secret(BaseModel):
    """공용 비밀번호와 개인 비밀번호 중 하나."""

    pin: Pin | None = None
    password: Annotated[str, Field(max_length=200)] | None = None

    @model_validator(mode="after")
    def only_one(self) -> Self:
        if (self.pin is None) == (self.password is None):
            raise ValueError("비밀번호를 입력해 주세요.")
        return self


def shown(conn: Conn) -> dict[str, Any]:
    """관리자에게 보여 주는 상태. 숫자는 저장하지 않으므로 다시 볼 수 없다."""
    row = conn.execute("select pin_hash is not null as set, set_at from tablet_pin").fetchone()
    return dict(row) if row and row["set"] else {"set": False, "set_at": None}


def choose(conn: Conn, pin: str | None) -> None:
    """None이면 사용을 중지한다. 바꾸면 잠긴 기기도 풀린다."""
    conn.execute(
        """insert into tablet_pin (pin_hash) values (%s)
           on conflict (only_row) do update set pin_hash = excluded.pin_hash, set_at = now()""",
        (auth.hash_password(pin) if pin else None,),
    )
    conn.execute("delete from tablet_pin_failures")


def start_with(conn: Conn, pin: str) -> None:
    """설정 파일의 첫 값. 화면에서 한 번이라도 정했거나 사용을 중지했으면 쓰지 않는다."""
    if not pin or conn.execute("select 1 from tablet_pin").fetchone():
        return
    if re.fullmatch(FORMAT, pin):
        choose(conn, pin)
    else:
        log.warning("TABLET_PIN은 숫자 4~8자리여야 합니다. 공용 비밀번호를 정하지 않고 시작합니다.")


def state(conn: Conn, token: str) -> dict[str, bool]:
    return {"set": shown(conn)["set"], "locked": _locked(conn, token) is not None}


def leave(conn: Conn, token: str, pin: str) -> str:
    """아이들 화면을 연 선생님의 계정으로 돌아가는 새 토큰을 돌려준다."""
    opener = auth.opener(conn, token)
    if opener is None:
        raise LoginRefused("이 기기에는 돌아갈 선생님 화면이 없습니다.")
    _check(conn, token, pin)
    auth.log_out(conn, token)
    return auth.open_session(conn, opener["id"])


def open_check(conn: Conn, token: str, pin: str) -> int:
    """인원 확인을 연다. 아이디를 묻지 않으므로 이 기기의 계정(등록한 태블릿이나 화면을 연 선생님)으로 남긴다."""
    row = conn.execute(
        """select t.id from sessions s join teachers t on t.id = s.teacher_id
           where s.token_hash = %s and (s.student_screen or t.role = 'tablet')""",
        (auth.digest(token),),
    ).fetchone()
    if row is None:
        raise LoginRefused("태블릿 화면에서만 사용할 수 있습니다.")
    _check(conn, token, pin)
    auth.start_check(conn, token, row["id"])
    return int(row["id"])


def _check(conn: Conn, token: str, pin: str) -> None:
    conn.execute("select pg_advisory_xact_lock(7320)")  # 동시에 여러 번 눌러도 틀린 횟수를 차례로 센다.
    row = conn.execute("select pin_hash from tablet_pin where pin_hash is not null").fetchone()
    if row is None:
        raise LoginRefused("공용 비밀번호를 정하지 않았습니다. 선생님의 비밀번호를 입력해 주세요.")
    if refusal := _locked(conn, token):
        raise LoginRefused(refusal)
    device = auth.digest(token)
    if auth.password_matches(pin, row["pin_hash"]):
        conn.execute("delete from tablet_pin_failures where device = %s", (device,))
        return
    conn.execute("delete from tablet_pin_failures where failed_at < now() - interval '1 day'")
    conn.execute("insert into tablet_pin_failures (device) values (%s)", (device,))
    if refusal := _locked(conn, token):
        owner = conn.execute("select t.name from sessions s join teachers t on t.id = s.teacher_id where s.token_hash = %s", (device,)).fetchone()
        assert owner is not None
        # 기기마다 하루에 한 번만 알린다.
        todos.add(
            conn, f"tablet-pin:{device.hex()[:16]}:{_day(conn)}", "태블릿", f"공용 비밀번호를 여러 번 틀려 잠긴 기기가 있습니다 ({owner['name']})",
            "#/teachers/tablets", "admin",
        )
        raise LoginRefused(refusal)
    raise LoginRefused("공용 비밀번호가 맞지 않습니다.")


def _locked(conn: Conn, token: str) -> str | None:
    """잠긴 이유."""
    row = conn.execute(
        """select count(*) filter (where device = %s and failed_at > now() - make_interval(mins => %s)) as here,
                  count(*) filter (where failed_at > now() - make_interval(mins => %s)) as everywhere from tablet_pin_failures""",
        (auth.digest(token), LOCK_MINUTES, ALL_MINUTES),
    ).fetchone()
    assert row is not None
    if row["here"] >= MAX_FAILURES:
        return f"공용 비밀번호를 {MAX_FAILURES}번 틀려 {LOCK_MINUTES}분 동안 잠겼습니다. 선생님의 비밀번호로는 열 수 있습니다."
    if row["everywhere"] >= ALL_FAILURES:
        return "여러 태블릿에서 공용 비밀번호를 많이 틀려 잠시 잠겼습니다. 선생님의 비밀번호로는 열 수 있습니다."
    return None


def _day(conn: Conn) -> str:
    row = conn.execute("select current_date::text as day").fetchone()
    assert row is not None
    return str(row["day"])
