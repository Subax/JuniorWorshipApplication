"""카카오 로그인. 카카오에서는 회원번호만 받으며, 미리 연결한 교사만 들어올 수 있다."""

import secrets
from urllib.parse import urlencode

import httpx

from app.auth import digest
from app.config import Settings
from app.db import Conn
from app.forms import Refused

TRIP_MINUTES = 10


class KakaoFailed(Exception):
    pass


class Kakao:
    def __init__(self, http: httpx.Client, key: str, secret: str, redirect_uri: str) -> None:
        self._http = http
        self._key = key
        self._secret = secret
        self._redirect_uri = redirect_uri

    def login_url(self, state: str) -> str:
        query = {"client_id": self._key, "redirect_uri": self._redirect_uri, "response_type": "code", "state": state}
        return f"https://kauth.kakao.com/oauth/authorize?{urlencode(query)}"

    def who(self, code: str) -> int:
        """카카오 회원번호. 토큰은 확인에만 쓰고 저장하지 않는다."""
        form = {
            "grant_type": "authorization_code",
            "client_id": self._key,
            "client_secret": self._secret,
            "redirect_uri": self._redirect_uri,
            "code": code,
        }
        try:
            token = self._http.post("https://kauth.kakao.com/oauth/token", data=form).raise_for_status().json()
            me = self._http.get(
                "https://kapi.kakao.com/v2/user/me", headers={"Authorization": f"Bearer {token['access_token']}"}
            ).raise_for_status().json()
            return int(me["id"])
        except (httpx.HTTPError, ValueError, KeyError) as error:
            raise KakaoFailed from error


def open_kakao(settings: Settings) -> Kakao | None:
    if not (settings.kakao_key and settings.kakao_secret and settings.app_url):
        return None
    return Kakao(
        httpx.Client(timeout=10), settings.kakao_key, settings.kakao_secret, f"{settings.app_url}/api/kakao/callback"
    )


def depart(conn: Conn, teacher_id: int | None) -> str:
    state = secrets.token_urlsafe(32)
    conn.execute("delete from kakao_trips where expires_at < now()")
    conn.execute(
        "insert into kakao_trips values (%s, %s, now() + make_interval(mins => %s))",
        (digest(state), teacher_id, TRIP_MINUTES),
    )
    return state


def arrive(conn: Conn, state: str) -> tuple[bool, int | None]:
    """(유효한 요청인지, 계정을 연결할 교사). 한 번만 쓸 수 있다."""
    row = conn.execute(
        "delete from kakao_trips where state_hash = %s and expires_at > now() returning teacher_id", (digest(state),)
    ).fetchone()
    return (False, None) if row is None else (True, row["teacher_id"])


def link(conn: Conn, teacher_id: int, kakao_id: int) -> None:
    taken = conn.execute("select 1 from teachers where kakao_id = %s and id <> %s", (kakao_id, teacher_id)).fetchone()
    if taken:
        raise Refused("이미 다른 선생님과 연결된 카카오 계정입니다.")
    conn.execute("update teachers set kakao_id = %s where id = %s", (kakao_id, teacher_id))
