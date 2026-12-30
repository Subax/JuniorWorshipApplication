"""보호자의 신청 화면과 입금 알림 휴대폰의 주소. 교회 밖에 열린 서버에만 있다.

이름, 연락처, 입금자명을 돌려주는 주소를 추가하지 않는다. 입력한 내용을 오류 문구나 기록에 남기지 않는다.
"""

import ipaddress
import re
import secrets
from collections.abc import Iterator
from datetime import datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints

from app import intake, preferences, seats, signups
from app.config import Church
from app.db import Conn, Row
from app.deposits import deposit_name
from app.deps import Services, now
from app.sources import KST

MODULES = {"book": "orders", "event": "events"}
"""신청의 종류마다 켜져 있어야 하는 모듈."""
CLOCK_ERROR = timedelta(days=7)
"""휴대폰이 보낸 시각이 이보다 어긋나면 받지 않는다."""


def _digits(value: Any) -> Any:
    return re.sub(r"[-.\s]", "", value) if isinstance(value, str) else value


Receipt = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{32}$")]
Quantity = Annotated[int, Field(ge=1, le=20)]


class OrderBody(signups.Answers):
    receipt: Receipt
    """신청 화면을 열 때 받은 값. 두 번 눌러도 한 번만 접수되고, 본인 신청을 여는 링크가 된다."""
    child_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20, pattern=r"^[가-힣A-Za-z][가-힣A-Za-z .'-]*$")]
    grade: int
    phone: Annotated[str, BeforeValidator(_digits), StringConstraints(pattern=r"^01[0-9]{8,9}$")]
    quantity: Quantity = 1
    agreed: Literal[True]
    """개인정보 수집과 이용 동의."""
    guardian: Literal[True]
    """보호자가 직접 작성했다는 확인."""


class QuantityBody(BaseModel):
    quantity: Quantity


class MealsBody(BaseModel):
    meals: Annotated[list[int], Field(max_length=60)]


class CodeBody(BaseModel):
    code: Annotated[str, BeforeValidator(_digits), StringConstraints(pattern=r"^[0-9]{8}$")]


class AlertBody(BaseModel):
    text: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    """알림의 제목과 본문."""
    received_at: datetime
    alert_id: Annotated[str, StringConstraints(max_length=200)] | None = None


class Limiter:
    """주소마다 정한 시간 안의 횟수를 센다. 서버를 다시 시작하면 처음부터 센다."""

    def __init__(self, limit: int, minutes: int) -> None:
        self._limit = limit
        self._seconds = minutes * 60
        self._lock = Lock()
        self._times: dict[str, list[float]] = {}

    def count(self, key: str) -> None:
        with self._lock:
            start = monotonic() - self._seconds
            if len(self._times) > 10_000:
                self._times = {name: times for name, times in self._times.items() if times[-1] > start}
            times = [at for at in self._times.get(key, []) if at > start]
            if len(times) >= self._limit:
                raise HTTPException(429, "요청이 많습니다. 10분 뒤에 다시 시도해 주세요.")
            self._times[key] = [*times, monotonic()]


def _address(request: Request) -> str:
    """접속한 주소. Caddy가 알려 준 주소를 uvicorn이 넣어 준다. IPv6은 한 집이 쓰는 묶음(/64)으로 센다."""
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    return str(ipaddress.ip_network((address, 64), strict=False)) if address.version == 6 else host


def intake_router(services: Services, pool: ConnectionPool[Conn]) -> APIRouter:
    base = services.settings.church
    # 교회 와이파이에서는 여러 보호자가 같은 주소로 접속하므로 넉넉하게 둔다.
    writes, codes, all_codes = Limiter(40, 10), Limiter(10, 10), Limiter(30, 10)

    def connect() -> Iterator[Conn]:
        """신청 화면만의 역할로 연결한다. 앨범의 역할과 섞지 않는다."""
        with pool.connection() as conn:
            yield conn

    Box = Annotated[Conn, Depends(connect)]

    def church_now(conn: Box) -> Church:
        church = preferences.shown(conn, base)
        if not church.modules.intersection(MODULES.values()):
            raise HTTPException(404, "지금은 신청을 받지 않습니다.")
        return church

    Open = Annotated[Church, Depends(church_now)]
    api = APIRouter(prefix="/api", dependencies=[Depends(church_now)])

    def offer(conn: Conn, church: Church, token: str) -> Row:
        found = intake.offer(conn, token)
        if found is None or MODULES[found["kind"]] not in church.modules:
            raise HTTPException(404, "신청을 찾을 수 없습니다. 링크를 다시 확인해 주세요.")
        return found

    def mine(conn: Conn, church: Church, receipt: str, found: Row | None) -> dict[str, Any]:
        if found is None or MODULES[found["kind"]] not in church.modules:
            raise HTTPException(404, "신청을 찾을 수 없습니다. 링크를 다시 확인해 주세요.")
        # 계좌는 입금 전인 신청에만 보여 준다.
        account = intake.account(conn) if found["state"] == "waiting" else None
        return {**found, "account": account, "event": intake.event_status(conn, receipt, now())}

    @api.get("/order-form/{token}")
    def read_form(token: str, conn: Box, church: Open) -> dict[str, Any]:
        found = offer(conn, church, token)
        event = signups.shown(conn, found["id"]) if found["kind"] == "event" else None
        return {
            **{name: found[name] for name in ("kind", "name", "price", "closes_on", "note", "state")},
            "grades": list(church.grades),
            "keep_days": intake.keep_days(conn, church),
            "receipt": secrets.token_urlsafe(24),
            "event": event and {
                **{name: event[name] for name in ("starts_on", "ends_on", "place", "gathering", "supplies", "capacity", "asks", "meals")},
                "allergies": list(signups.ALLERGIES) if "allergies" in event["asks"] else [],
                "full": not seats.has_room(conn, found["id"]),
            },
        }

    @api.post("/order-form/{token}", status_code=201)
    def submit(token: str, body: OrderBody, request: Request, conn: Box, church: Open) -> dict[str, Any]:
        writes.count(_address(request))
        if body.grade not in church.grades:
            raise HTTPException(422, "학년을 다시 선택해 주세요.")
        found = offer(conn, church, token)
        answers = signups.Answers(**{name: getattr(body, name) for name in signups.Answers.model_fields})
        if found["kind"] == "event":
            if body.quantity != 1:
                raise HTTPException(422, "아이마다 한 번씩 신청해 주세요.")
            signups.check(signups.shown(conn, found["id"]), answers)
        elif answers != signups.Answers():
            raise HTTPException(422, "이 신청에서 받지 않는 항목이 있습니다.")
        made = intake.submit(conn, found, body.receipt, body.child_name, body.grade, body.phone, body.quantity, answers)
        name = deposit_name(body.child_name, made["number"])
        return {**mine(conn, church, body.receipt, made), "deposit_name": name, "receipt": body.receipt}

    @api.get("/my-order/{receipt}")
    def read_mine(receipt: str, conn: Box, church: Open) -> dict[str, Any]:
        return mine(conn, church, receipt, intake.status(conn, receipt))

    @api.put("/my-order/{receipt}")
    def change_quantity(receipt: str, body: QuantityBody, request: Request, conn: Box, church: Open) -> dict[str, Any]:
        writes.count(_address(request))
        return mine(conn, church, receipt, intake.change(conn, receipt, body.quantity))

    @api.delete("/my-order/{receipt}")
    def cancel(receipt: str, request: Request, conn: Box, church: Open) -> dict[str, Any]:
        writes.count(_address(request))
        return mine(conn, church, receipt, intake.change(conn, receipt, 0))

    @api.post("/my-order/{receipt}/accept")
    def accept(receipt: str, request: Request, conn: Box, church: Open) -> dict[str, Any]:
        """대기하던 가정이 안내받은 자리를 수락한다."""
        writes.count(_address(request))
        return mine(conn, church, receipt, intake.accept(conn, receipt, now()))

    @api.put("/my-order/{receipt}/meals")
    def change_meals(receipt: str, body: MealsBody, request: Request, conn: Box, church: Open) -> dict[str, Any]:
        writes.count(_address(request))
        return mine(conn, church, receipt, intake.change_meals(conn, receipt, body.meals, now()))

    @api.post("/bank/link")
    def link_phone(body: CodeBody, request: Request, conn: Box) -> dict[str, str]:
        codes.count(_address(request))
        all_codes.count("")
        key = intake.link_phone(conn, body.code)
        if key is None:
            raise HTTPException(401, "연결 코드가 맞지 않거나 시간이 지났습니다.")
        return {"key": key}

    def phone(conn: Box, authorization: Annotated[str, Header()] = "") -> int:
        found = intake.phone(conn, authorization.removeprefix("Bearer ").strip())
        if found is None:
            raise HTTPException(401, "연결이 해제된 휴대폰입니다. 다시 연결해 주세요.")
        return found

    Phone = Annotated[int, Depends(phone)]

    @api.post("/bank/alerts")
    def receive_alert(body: AlertBody, phone_id: Phone, conn: Box) -> dict[str, str]:
        at = body.received_at if body.received_at.tzinfo else body.received_at.replace(tzinfo=KST)
        if not now() - CLOCK_ERROR < at < now() + CLOCK_ERROR:
            raise HTTPException(422, "휴대폰의 날짜와 시각을 확인해 주세요.")
        return {"result": intake.bank_alert_arrived(conn, phone_id, body.text, at.astimezone(KST), body.alert_id)}

    @api.post("/bank/signal")
    def receive_signal(phone_id: Phone, conn: Box) -> dict[str, bool]:
        """하루 한 번 보내는 연결 확인 신호."""
        intake.signal(conn, phone_id)
        return {"ok": True}

    return api
