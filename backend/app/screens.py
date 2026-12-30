"""역할마다 어느 화면을 여는지. 관리자는 '설정, 선생님과 권한, 역할별 화면'에서 화면을 숨기기만 한다.

화면의 이름은 메뉴(frontend/src/menu.tsx)의 주소와 같다. 홈과 내 설정, 관리자만 여는 설정은 여기에 없으므로 끄거나 켤 수 없다.
역할이 여러 개이면 하나라도 열려 있는 화면을 연다. 관리자에게는 언제나 모두 열려 있다.
학생용 태블릿과 교회 밖에 열린 서버는 이 표를 쓰지 않는다. 확인은 deps.Me 한 곳에서 한다.
"""

from collections.abc import Collection, Mapping
from typing import get_args

from app.auth import Duty, Teacher
from app.db import Conn

ROLES: tuple[str, ...] = ("none", *get_args(Duty))
"""none은 역할이 하나도 없는 선생님."""
CLOSED = "지금 역할에서는 열 수 없는 화면입니다. 필요하면 관리자 선생님에게 말씀해 주세요."

_STAFF = ("pastor", "homeroom", "events", "broadcast")
SCREENS: dict[str, tuple[str, ...]] = {
    "children": ROLES, "attendance": ROLES, "care": ROLES, "safety": ROLES, "talents": ROLES, "newcomers": ROLES, "awards": ROLES,
    "captions": _STAFF, "worship": ROLES, "cover": ROLES, "sound": _STAFF, "lesson": ROLES,
    "events": ROLES, "orders": ("events", "pastor"), "discussions": ROLES, "seeds": ROLES,
    "wiki": ROLES, "drive": ROLES, "weekly": ("pastor",), "photos": ROLES, "upload": ROLES, "review": ROLES,
}
"""화면과, 그 화면을 원래 열 수 있는 역할. 실제 권한은 기능마다 permissions.py로 확인하며 여기에서 넓어지지 않는다."""

ADDRESSES: dict[str, tuple[str, ...]] = {
    # 홈과 내 설정. 빈 값은 모든 선생님에게 언제나 열려 있다는 뜻이다.
    "/api/me": (), "/api/today": (), "/api/inbox": (), "/api/todos": (), "/api/manittos": (), "/api/mottos": (), "GET /api/duties": (),
    # 아이들
    "/api/children": ("children",), "/api/classes": ("children",), "/api/faces": ("children",), "/api/students": ("children",),
    "GET /api/students": ("children", "orders", "events", "photos"),
    "/api/attendance": ("attendance",), "/api/care": ("care",), "/api/safety": ("safety",), "/api/talents": ("talents",),
    "/api/newcomers": ("newcomers",), "/api/awards": ("awards",),
    # 예배
    "/api/captions": ("captions",), "/api/sunday": ("captions",), "/api/sound": ("sound",), "/api/lesson": ("lesson",),
    "/api/duties": ("worship",), "/api/cover": ("cover",), "GET /api/cover": ("cover", "worship"), "/api/cover/duties": ("cover", "worship"),
    # 행사, 신청과 입금
    "/api/events": ("events",), "GET /api/events": ("events", "orders", "wiki"), "/api/event-tasks": ("events",), "/api/calendar": ("events",),
    "/api/orders": ("orders",), "/api/orders/applications": ("orders", "events"),
    # 토론, 문서
    "/api/discussions": ("discussions",), "/api/discussions/seeds": ("discussions", "seeds"),
    "/api/wiki": ("wiki",), "/api/drive": ("drive",), "/api/weekly": ("weekly",),
    "/api/ai/status": ("events", "discussions", "wiki", "lesson"),
    # 사진
    "/api/gallery": ("photos",), "/api/photos": ("photos",), "/api/albums": ("photos",), "/api/students/{student_id}/album": ("photos",),
    "/api/photos/{photo_id}/people": ("photos", "review"), "/api/photos/{photo_id}/{size}.jpg": ("photos", "review"),
    "/api/review": ("review",), "/api/upload": ("upload",), "/api/activities": ("upload",), "/api/photos/retry-failed": ("upload",),
}
"""주소와, 그 주소를 쓰는 화면. 하나라도 열려 있으면 답한다. 적지 않은 주소는 앞부분이 가장 길게 같은 줄을 따른다.
'GET '으로 시작하는 줄은 그 주소를 읽을 때만 쓴다. 새 주소가 빠지면 tests/test_role_screens.py가 실패한다."""


def known(hidden: Mapping[str, Collection[str]]) -> dict[str, list[str]]:
    """저장하는 모양. 없어진 화면이 섞여 있어도 나머지는 계속 숨긴다. 홈과 관리자의 화면은 표에 없으므로 남지 않는다."""
    return {role: sorted(SCREENS.keys() & set(hidden.get(role, ()))) for role in ROLES}


def hidden(conn: Conn) -> dict[str, list[str]]:
    """역할마다 숨긴 화면. 선생님의 요청마다 확인하므로 설정 전체 대신 이 항목만 읽는다."""
    row = conn.execute("select value from church_settings where key = 'screens'").fetchone()
    return known(row["value"]["hidden"]) if row else {}


def owners(method: str, path: str) -> tuple[str, ...] | None:
    """path는 번호 대신 {student_id}가 들어 있는 원래의 모양. 표에 없는 주소이면 None."""
    if (exact := ADDRESSES.get(f"{method} {path}")) is not None:
        return exact
    while path:
        if path in ADDRESSES:
            return ADDRESSES[path]
        path = path.rpartition("/")[0]
    return None


def closed_to(me: Teacher, hidden: Mapping[str, Collection[str]]) -> frozenset[str]:
    """이 선생님에게 닫힌 화면."""
    if me.role != "teacher":
        return frozenset()
    mine: list[str] = [*me.roles] or ["none"]
    return frozenset(
        screen for screen, roles in SCREENS.items() if not any(role in roles and screen not in hidden.get(role, ()) for role in mine)
    )


def is_hidden(me: Teacher, owners: Collection[str], hidden: Mapping[str, Collection[str]]) -> bool:
    """관리자가 숨겨서 이 화면들이 모두 닫혔는지. 원래 열 수 없던 화면은 기능마다 있는 확인이 막고 이유를 알린다."""
    return closed_to(me, hidden).issuperset(owners) and not closed_to(me, {}).issuperset(owners)


def screen_at(href: str) -> str:
    """할 일의 주소("#/orders/deposits")가 여는 화면."""
    return href.removeprefix("#/").split("/")[0]
