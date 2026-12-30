"""선생님 한 명의 알림. 홈의 확인할 일(/today)과 같은 자료를 여기에서 모은다.

읽음만 저장하고(inbox_reads), 알림의 내용은 볼 때마다 원래 기록에서 읽는다. 끝낸 일은 알림에서도 사라진다.
"""

from collections.abc import Collection
from datetime import date, datetime, timedelta
from typing import Any

from app import backup, cover, duties, manitto, permissions, screens, todos
from app.auth import Teacher
from app.config import Church
from app.db import Conn

DUTY_DAYS = 14
"""맡은 순서를 이만큼 전부터 알린다."""
KEPT_DAYS = 30
"""관리자가 보낸 알림이 남아 있는 기간."""


def for_home(conn: Conn, me: Teacher, church: Church, now: datetime) -> dict[str, Any]:
    """이 선생님이 확인할 것. 이 선생님에게 숨긴 화면의 일은 빠지고, 내가 맡은 순서는 남는다."""
    closed = screens.closed_to(me, church.hidden)
    coming = duties.coming(conn, now.date())
    return {
        "duties": [duty for duty in coming if duty["teacher_id"] == me.id],
        "swaps": [duty for duty in coming if duty["swap_wanted"] and duty["teacher_id"] != me.id and "worship" not in closed],
        "greetings": manitto.mine(conn, me),
        "backup_problem": backup.problem(conn, now) if permissions.is_admin(me) else None,
        "todos": todos.mine(conn, me, church.modules),
    }


def read(conn: Conn, me: Teacher, church: Church, now: datetime) -> list[dict[str, Any]]:
    """맡은 일과 요청은 가까운 날부터, 나머지는 최근 것부터."""
    items = _items(conn, me, church, now)
    keys = [item["key"] for item in items]
    seen = {row["key"] for row in conn.execute("select key from inbox_reads where teacher_id = %s and key = any(%s)", (me.id, keys))}
    return [{**item, "read": item["key"] in seen} for item in items]


def mark(conn: Conn, me: Teacher, church: Church, now: datetime, keys: Collection[str], read: bool) -> None:
    if not read:
        conn.execute("delete from inbox_reads where teacher_id = %s and key = any(%s)", (me.id, list(keys)))
        return
    # 내 목록에 있는 알림만 저장한다.
    mine = [item["key"] for item in _items(conn, me, church, now) if item["key"] in keys]
    conn.execute("insert into inbox_reads (teacher_id, key) select %s, unnest(%s::text[]) on conflict do nothing", (me.id, mine))


def _items(conn: Conn, me: Teacher, church: Church, now: datetime) -> list[dict[str, Any]]:
    found, today = for_home(conn, me, church, now), now.date()
    last_day = today + timedelta(days=DUTY_DAYS)
    items = [
        _item(f"duty:{duty['held_on']}:{duty['kind']}", f"{_day(duty['held_on'])} {duties.LABELS[duty['kind']]} 순서를 맡았습니다", "#/worship")
        for duty in found["duties"]
        if duty["held_on"] <= last_day
    ]
    if "roster" in church.modules:
        items += [
            _item(f"class:{each['id']}", f"{_day(each['held_on'])} {each['name']} 대타를 맡았습니다", "#/cover")
            for each in cover.requests(conn, today)
            if each["taken_by"] == me.id and each["held_on"] <= last_day
        ]
    else:
        # 대타 기능을 켜면 같은 요청이 할 일로 나온다.
        items += [
            _item(
                f"swap:{duty['held_on']}:{duty['kind']}",
                f"{_day(duty['held_on'])} {duties.LABELS[duty['kind']]} 순서를 맡아 줄 선생님을 찾습니다", "#/worship",
            )
            for duty in found["swaps"]
        ]
    items += [_item(f"greet:{person['id']}", f"{person['name']} 선생님께 안부를 전해 주세요", "#/") for person in found["greetings"]]
    if found["backup_problem"]:
        # 해결할 때까지 날마다 새 알림이 된다.
        items.append(_item(f"backup:{today}", found["backup_problem"], "#/updates/backups"))
    dated = [_item(f"todo:{todo['id']}", todo["title"], todo["href"], todo["created_at"]) for todo in found["todos"]]
    dated += [
        _item(f"sent:{sent['id']}", sent["title"], None, sent["sent_at"], sent["body"].replace("#{이름}", me.name))
        for sent in conn.execute(
            "select id, title, body, sent_at from alert_sends where %s = any(receivers) and sent_at > %s", (me.id, now - timedelta(days=KEPT_DAYS))
        )
    ]
    items += sorted(dated, key=lambda item: item["at"], reverse=True)
    # 맡은 일은 화면을 숨겨도 알리되, 열리지 않는 주소로 보내지 않는다.
    closed = screens.closed_to(me, church.hidden)
    return [{**item, "href": None} if item["href"] and screens.screen_at(item["href"]) in closed else item for item in items]


def _item(key: str, title: str, href: str | None, at: datetime | None = None, text: str | None = None) -> dict[str, Any]:
    return {"key": key, "title": title, "text": text, "href": href, "at": at}


def _day(day: date) -> str:
    return f"{day.month}월 {day.day}일"
