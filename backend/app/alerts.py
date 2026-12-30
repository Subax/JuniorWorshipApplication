"""카카오 알림톡. 교사 이름과 번호만 외부로 보내며 학생 정보는 넣지 않는다."""

import hashlib
import hmac
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Protocol

import httpx
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app import todos
from app.config import AlertSettings, Settings
from app.db import Conn

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
STALE = timedelta(days=1)


class AlertRefused(Exception):
    """업체가 거절한 알림. 다시 보내도 결과가 같다."""


class AlertUnavailable(Exception):
    """연결 문제. 잠시 후 다시 보낸다."""


class AlertNotSent(AlertUnavailable):
    """업체에 닿지 않은 것이 확실한 연결 문제. 두 번 발송될 걱정 없이 다시 보낼 수 있다."""


class Sender(Protocol):
    def send(self, phone: str, template: str, variables: dict[str, str]) -> None: ...


class Solapi:
    URL = "https://api.solapi.com/messages/v4/send-many/detail"
    BALANCE = "https://api.solapi.com/cash/v1/balance"
    """열쇠가 맞는지 확인할 때 읽는 잔액 (https://solapi.com/developers/api/getBalance)."""

    def __init__(self, http: httpx.Client, key: str, secret: str, alerts: AlertSettings) -> None:
        self._http = http
        self._key = key
        self._secret = secret
        self._alerts = alerts

    def send(self, phone: str, template: str, variables: dict[str, str]) -> None:
        template_id = self._alerts.templates.get(template)
        if not template_id:
            raise AlertRefused(f"알림톡 템플릿이 등록되지 않았습니다: {template}")
        message = {
            "to": phone,
            "from": self._alerts.sender_phone,
            "kakaoOptions": {
                "pfId": self._alerts.channel_id,
                "templateId": template_id,
                "variables": {f"#{{{name}}}": value for name, value in variables.items()},
                "disableSms": True,
            },
        }
        try:
            response = self._http.post(self.URL, json={"messages": [message]}, headers=self.sign(self._key, self._secret))
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            raise AlertNotSent("연결 실패") from error
        except httpx.HTTPError as error:
            raise AlertUnavailable("연결 실패") from error
        if response.status_code == 429:
            raise AlertNotSent("응답 오류 429")
        if response.status_code >= 500:
            raise AlertUnavailable(f"응답 오류 {response.status_code}")
        body = response.json() if response.content else {}
        failed = body.get("failedMessageList") or []
        if response.is_error or failed:
            reason = failed[0].get("statusMessage") if failed else body.get("errorMessage")
            raise AlertRefused(reason or f"응답 오류 {response.status_code}")

    @staticmethod
    def sign(key: str, secret: str) -> dict[str, str]:
        date = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        salt = secrets.token_hex(16)
        signature = hmac.new(secret.encode(), (date + salt).encode(), hashlib.sha256).hexdigest()
        return {"Authorization": f"HMAC-SHA256 apiKey={key}, date={date}, salt={salt}, signature={signature}"}


def open_sender(settings: Settings) -> Sender | None:
    if not (settings.solapi_key and settings.solapi_secret and settings.church.alerts.channel_id):
        return None
    return Solapi(httpx.Client(timeout=20), settings.solapi_key, settings.solapi_secret, settings.church.alerts)


def schedule(conn: Conn, key: str, teacher_id: int, template: str, variables: dict[str, str], due_at: datetime) -> None:
    conn.execute(
        """insert into alerts (key, teacher_id, template, variables, due_at) values (%s, %s, %s, %s, %s)
           on conflict (key) do nothing""",
        (key, teacher_id, template, Jsonb(variables), due_at),
    )


def send_due(pool: ConnectionPool[Conn], sender: Sender, now: datetime) -> None:
    offline: bool | None = None
    with pool.connection() as conn:
        conn.execute("update alerts set state = 'skipped' where state = 'waiting' and due_at < %s", (now - STALE,))
        due = conn.execute(
            """select a.id, a.template, a.variables, t.phone, t.active and t.alert_consent_on is not null as allowed
               from alerts a join teachers t on t.id = a.teacher_id
               where a.state = 'waiting' and a.due_at <= %s order by a.due_at, a.id""",
            (now,),
        ).fetchall()
    for alert in due:
        state, error = "sent", None
        if not alert["allowed"]:
            state = "skipped"
        else:
            try:
                sender.send(alert["phone"], alert["template"], alert["variables"])
                offline = False
            except AlertRefused as refusal:
                state, error, offline = "failed", str(refusal), False
            except AlertUnavailable as outage:
                state, error, offline = "waiting", str(outage), True
        if error:
            log.warning("알림 %s 발송 실패: %s", alert["id"], error)
        with pool.connection() as conn:
            conn.execute(
                """update alerts set attempts = attempts + 1, error = %(error)s,
                     state = case when %(state)s = 'waiting' and attempts + 1 >= %(max)s then 'failed' else %(state)s end
                   where id = %(id)s""",
                {"state": state, "error": error, "max": MAX_ATTEMPTS, "id": alert["id"]},
            )
    if offline is not None:
        # 보낼 알림이 없으면 연결 상태를 알 수 없으므로 그대로 둔다.
        with pool.connection() as conn:
            todos.keep(
                conn, offline, "alerts-offline", "연결", "카톡 알림 발송 업체에 연결되지 않습니다", "#/connections", "admin"
            )
