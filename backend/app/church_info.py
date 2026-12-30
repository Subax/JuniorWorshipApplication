"""로그인 전에도 화면에 필요한 교회 정보."""

from typing import Any, get_args

from app import colors, preferences
from app.config import Church, Place
from app.db import Conn, Row
from app.deps import today


def read(conn: Conn, base: Church, face_login: bool, kakao_login: bool) -> dict[str, Any]:
    church = preferences.shown(conn, base)
    return {
        "name": church.name,
        "ministry": church.ministry,
        "theme": church.theme,
        "motto": church.mottos.get(today().year),
        "grades": list(church.grades),
        "face_login": face_login,
        "kakao_login": kakao_login,
        "logo": _url(church.logo) if church.logo else None,
        "backgrounds": {place: _background(conn, church, place) for place in get_args(Place)},
        "modules": sorted(church.modules),
    }


def picture(conn: Conn, picture_id: str) -> Row | None:
    return conn.execute("select media_type, body from church_pictures where id = %s", (picture_id,)).fetchone()


def _background(conn: Conn, church: Church, place: str) -> dict[str, Any] | None:
    """오늘 보여 줄 배경. 기간이 겹치면 기간을 정한 것 중 늦게 시작한 배경이 우선한다."""
    day = today()
    open_now = [
        item for item in church.backgrounds
        if place in item.places and (item.starts_on is None or item.starts_on <= day) and (item.ends_on is None or day <= item.ends_on)
    ]
    if not open_now:
        return None
    chosen = max(open_now, key=lambda item: item.starts_on.toordinal() if item.starts_on else 0)
    row = conn.execute("select shade from church_pictures where id = %s", (chosen.picture,)).fetchone()
    # veil은 사진 위에 바탕색(paper)을 덮는 농도. 그 위에 글자색(ink)으로 쓴다.
    return {"url": _url(chosen.picture), "veil": colors.veil(church.theme, row["shade"])} if row else None


def _url(picture_id: str) -> str:
    return f"/api/church/pictures/{picture_id}"
