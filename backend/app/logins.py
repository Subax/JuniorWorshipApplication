"""로그인의 두 번째 확인과 선생님의 기기.

처음 보는 기기에서는 비밀번호가 맞는지 알려 주지 않고 8자리 확인 번호를 묻는다. 번호는 이미 로그인한 본인의 기기나 관리자가 만든다.
통과한 기기는 쿠키로 기억한다. 쿠키의 값은 해시로만 저장한다.
"""

import re
import secrets

from app import auth, todos
from app.auth import LoginRefused, digest
from app.db import Conn, Row

CODE_MINUTES = 10
WAIT_MINUTES = 30
"""비밀번호를 입력한 뒤 번호를 기다리는 시간. 관리자에게 전화해서 받는 동안을 넉넉하게 잡는다."""
MAX_WRONG = 5
WRONG_CODE = "확인 번호가 맞지 않거나 시간이 지났습니다. 다시 확인해 주세요. 계속 맞지 않으면 관리자에게 새 번호를 요청해 주세요."
"""카카오로 본인을 확인한 뒤의 문구."""
WRONG = "아이디, 비밀번호, 확인 번호 중 맞지 않는 것이 있습니다. 비밀번호부터 다시 입력해 주세요. 계속 맞지 않으면 관리자에게 새 번호를 요청해 주세요."


# 기기


def known(conn: Conn, token: str | None, teacher_id: int | None = None, login_id: str | None = None) -> int | None:
    """이 선생님이 확인을 마친 기기의 번호."""
    if not token:
        return None
    row = conn.execute(
        """select d.id from login_devices d join teachers t on t.id = d.teacher_id
           where d.token_hash = %s and d.expires_at > now() and (t.id = %s or t.login_id = %s)""",
        (digest(token), teacher_id, login_id),
    ).fetchone()
    return int(row["id"]) if row else None


def remember(conn: Conn, teacher_id: int, name: str, old: str | None) -> tuple[int, str]:
    """기기를 등록하고 새 쿠키 값을 돌려준다.

    old는 이 브라우저의 이전 값. 같은 브라우저를 쓰는 다른 선생님의 기기도 새 값으로 옮긴다. 다른 사람이 미리 심어 둔 값이면 여기서 버려진다.
    """
    token = secrets.token_urlsafe(32)
    if old:
        conn.execute("delete from login_devices where token_hash = %s and teacher_id = %s", (digest(old), teacher_id))
        conn.execute("update login_devices set token_hash = %s where token_hash = %s", (digest(token), digest(old)))
    row = conn.execute(
        """insert into login_devices (teacher_id, token_hash, name, expires_at) values (%s, %s, %s, now() + make_interval(days => %s))
           returning id""",
        (teacher_id, digest(token), name, auth.KNOWN_DAYS),
    ).fetchone()
    assert row is not None
    conn.execute("delete from login_devices where expires_at < now()")
    return int(row["id"]), token


def attach(conn: Conn, session: str, device_id: int) -> None:
    conn.execute("update sessions set device_id = %s where token_hash = %s", (device_id, digest(session)))


def device_of(conn: Conn, session: str) -> int | None:
    row = conn.execute("select device_id from sessions where token_hash = %s", (digest(session),)).fetchone()
    return row["device_id"] if row else None


def listed(conn: Conn, teacher_id: int, session: str) -> list[Row]:
    return conn.execute(
        """select d.id, d.name, d.added_at, d.seen_at, d.id is not distinct from %s as here,
                  exists (select from sessions s where s.device_id = d.id and s.expires_at > now()) as logged_in
           from login_devices d where d.teacher_id = %s and d.expires_at > now() order by here desc, d.seen_at desc, d.id""",
        (device_of(conn, session), teacher_id),
    ).fetchall()


def forget(conn: Conn, teacher_id: int, device_id: int) -> bool:
    """그 기기의 로그인을 끊는다. 다시 들어오려면 확인 번호가 필요하다."""
    gone = conn.execute("delete from login_devices where id = %s and teacher_id = %s", (device_id, teacher_id))
    # 관리자에게 간 알림은 지우지 않는다. 다른 사람의 계정으로 들어온 사람이 흔적을 감출 수 있다.
    todos.clear(conn, _todo(device_id, teacher_id))
    return gone.rowcount == 1


def log_out_everywhere(conn: Conn, teacher_id: int, keep_device: int | None = None) -> None:
    """모든 기기의 로그인을 끊고 기억한 기기를 지운다. keep_device는 로그인만 끊기고 기억에는 남는다."""
    conn.execute("delete from sessions where teacher_id = %s", (teacher_id,))
    rows = conn.execute("select id from login_devices where teacher_id = %s and id is distinct from %s", (teacher_id, keep_device)).fetchall()
    for row in rows:
        forget(conn, teacher_id, row["id"])
    conn.execute("delete from login_codes where teacher_id = %s", (teacher_id,))
    auth.forget_waits(conn, teacher_id)


def tell(conn: Conn, teacher_id: int, device_id: int, name: str) -> None:
    """새 기기의 로그인을 본인과 다른 관리자에게 알린다. 한 사람이 확인해도 다른 사람의 목록에는 남는다."""
    rows = conn.execute(
        """select a.id, t.name from teachers t, teachers a
           where t.id = %s and a.active and (a.id = t.id or a.role = 'admin') order by a.id""",
        (teacher_id,),
    ).fetchall()
    for row in rows:
        mine = row["id"] == teacher_id
        title = f"새 기기에서 로그인했습니다: {name}" if mine else f"{row['name']} 선생님이 새 기기에서 로그인했습니다: {name}"
        todos.add(conn, _todo(device_id, row["id"]), "계정", title, "#/settings" if mine else "#/teachers", row["id"])


def _todo(device_id: int, to: int) -> str:
    return f"login:{device_id}:{to}"


KINDS = (
    ("iPhone", "아이폰"), ("iPad", "아이패드"), ("SM-T|SM-X|Tablet", "안드로이드 태블릿"), ("Android", "안드로이드 휴대폰"),
    # 아이패드의 사파리는 자신을 맥으로 알린다.
    ("Macintosh.*Version/", "맥 또는 아이패드"), ("Macintosh", "맥"), ("Windows", "윈도우 컴퓨터"), ("CrOS", "크롬북"), ("Linux", "리눅스 컴퓨터"),
)
BROWSERS = (
    ("KAKAOTALK", "카카오톡"), ("NAVER", "네이버"), ("SamsungBrowser", "삼성 인터넷"), ("Edg", "엣지"), ("Whale", "웨일"),
    ("Firefox|FxiOS", "파이어폭스"), ("Chrome|CriOS", "크롬"), ("Safari", "사파리"),
)


def name_of(user_agent: str) -> str:
    """본인이 알아볼 수 있는 기기 이름. 브라우저가 알린 글자는 그대로 저장하지 않는다."""
    found = [next((name for mark, name in marks if re.search(mark, user_agent)), None) for marks in (KINDS, BROWSERS)]
    return " ".join(name for name in found if name) or "알 수 없는 기기"


# 확인 번호


def new_code(conn: Conn, teacher_id: int) -> str:
    code = f"{secrets.randbelow(10**8):08}"
    conn.execute(
        """insert into login_codes (teacher_id, code_hash, expires_at) values (%s, %s, now() + make_interval(mins => %s))
           on conflict (teacher_id) do update set code_hash = excluded.code_hash, expires_at = excluded.expires_at, failures = 0""",
        # 여덟 자리는 경우의 수가 적으므로 비밀번호와 같은 느린 해시를 쓴다.
        (teacher_id, auth.hash_password(code), CODE_MINUTES),
    )
    return code


def wait(conn: Conn, teacher_id: int | None, login_id: str | None = None, weak: bool = False) -> str:
    """처음 보는 기기에 맡길 값. 이 값이 있는 기기만 확인 번호를 입력할 수 있다. 비밀번호가 틀렸으면 teacher_id가 없다."""
    token = secrets.token_urlsafe(32)
    conn.execute("delete from login_waits where expires_at < now()")
    conn.execute(
        "insert into login_waits (token_hash, teacher_id, login_id, weak, expires_at) values (%s, %s, %s, %s, now() + make_interval(mins => %s))",
        (digest(token), teacher_id, login_id, weak, WAIT_MINUTES),
    )
    return token


def pass_code(conn: Conn, waiting: str | None, code: str, address: str) -> tuple[int, bool | None]:
    """번호가 맞으면 선생님의 번호와 비밀번호가 약한지(카카오이면 None)를 돌려준다. 실패 기록은 호출한 쪽에서 커밋해야 한다."""
    auth.check_crowd(conn, address)
    row = conn.execute(
        """select t.id, w.login_id, w.weak from login_waits w left join teachers t on t.id = w.teacher_id and t.active
           where w.token_hash = %s and w.expires_at > now()""",
        (digest(waiting or ""),),
    ).fetchone()
    if row is None:
        raise LoginRefused("시간이 지났습니다. 처음부터 다시 로그인해 주세요.")
    # 틀린 횟수를 먼저 올려서, 한꺼번에 보내도 번호 하나에 다섯 번만 맞춰 볼 수 있다.
    tried = conn.execute(
        """update login_codes set failures = failures + 1
           where teacher_id = %s and failures < %s and expires_at > now() returning code_hash""",
        (row["id"], MAX_WRONG),
    ).fetchone()
    # 맞춰 볼 번호가 없어도 같은 시간이 걸리게 해서, 비밀번호가 틀렸던 것을 숨긴다.
    if not auth.password_matches(code, tried["code_hash"] if tried else auth.NOBODY) or tried is None:
        auth.count_crowd(conn, address)
        raise LoginRefused(WRONG if row["login_id"] is not None else WRONG_CODE)
    teacher_id = int(row["id"])
    if row["login_id"] is not None:
        auth.forgive(conn, row["login_id"], address)
    conn.execute("delete from login_codes where teacher_id = %s", (teacher_id,))
    conn.execute("delete from login_waits where token_hash = %s", (digest(waiting or ""),))
    return teacher_id, row["weak"] if row["login_id"] is not None else None
