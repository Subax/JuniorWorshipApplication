"""화면에 필요한 교회 정보. 표어는 관리자가 입력한 값이 설정 파일보다 우선한다."""

from typing import Any

from app.config import Church
from app.db import Conn
from app.deps import today


def mottos(conn: Conn, church: Church) -> dict[int, str]:
    saved = {row["year"]: row["text"] for row in conn.execute("select year, text from mottos")}
    return church.mottos | saved


def read(conn: Conn, church: Church, face_login: bool, kakao_login: bool) -> dict[str, Any]:
    return {
        "name": church.name,
        "ministry": church.ministry,
        "theme": church.theme,
        "motto": mottos(conn, church).get(today().year),
        "grades": list(church.grades),
        "face_login": face_login,
        "kakao_login": kakao_login,
    }
