"""모든 요청이 서버의 기능에 닿기 전에 거치는 확인과, 모든 답에 붙이는 보안 표시.

업무 서버, 외부에 여는 서버, 업데이트 도우미가 함께 쓴다. 접속한 주소는 세는 데만 쓰고, 주소를 보고 권한을 주지 않는다.
"""

import hashlib
import hmac
import ipaddress
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings

log = logging.getLogger(__name__)

CHURCH_NETWORKS = ("192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8", "fd00::/8", "fe80::/10")
"""교회 와이파이의 주소. '교회 안에서만'으로 설치한 서버에서만 쓴다. 이 맥의 cloudflared가 쓰는 127.0.0.1은 넣지 않는다."""
LOOPBACK = ("localhost", "127.0.0.1", "::1")
READING = ("GET", "HEAD", "OPTIONS")
KAKAO_SHARE = "https://t1.kakaocdn.net/kakao_js_sdk/2.8.4/kakao.min.js"
"""카카오톡 공유에 쓰는 파일 하나. 화면(orders/Share.tsx)의 주소와 같아야 한다."""
WORK_POLICY = (
    f"default-src 'self'; script-src 'self' 'wasm-unsafe-eval' {KAKAO_SHARE}; img-src 'self' data: blob:; "
    "media-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self' https://sharer.kakao.com; frame-ancestors 'none'"
)
PUBLIC_POLICY = (
    "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
HEADERS = {
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}
PRIVATE = "private, no-store"
YEAR_S = 31_536_000

SMALL = 1_000_000
UPLOAD = 25_000_000
"""사진 한 장(20MB)과 양식의 나머지. 정확한 크기는 기능마다 다시 확인한다."""
FRAMES = 1_500_000
"""태블릿이 한 번에 보내는 얼굴 장면 네 장(한 장 300KB)과 양식의 나머지."""
UPLOADS = (
    "/api/students/import", "/api/settings/pictures", "/api/settings/import", "/api/orders/deposits/file",
    "/api/studio/status", "/api/studio/work", "/api/calendar/imports/files",
)


@dataclass(frozen=True)
class Rules:
    host: str
    """이 서버의 주소 이름. 비어 있으면 같은 와이파이의 개발 서버로 본다."""
    secure: bool
    """https로만 쓰는 서버인지."""
    church_only: bool = False
    policy: str = WORK_POLICY
    camera: bool = True
    limit: Callable[[str], int] = lambda _: SMALL


def work_limit(path: str) -> int:
    if path == "/api/tablet/identify":
        return FRAMES
    big = path.startswith(UPLOADS) or path.endswith("/receipts")
    return UPLOAD if big else SMALL


def work_rules(settings: Settings) -> Rules:
    return Rules(
        urlsplit(settings.app_url).hostname or "", settings.secure_cookies, church_only=settings.access == "church", limit=work_limit
    )


def public_rules(settings: Settings) -> Rules:
    """보호자 앨범과 신청 화면. 이 서버로 큰 파일을 보낼 일은 없다."""
    return Rules(
        urlsplit(settings.public_url).hostname or "", settings.secure_cookies, policy=PUBLIC_POLICY, camera=False, limit=lambda _: 500_000
    )


def invalid(_: Request, __: Exception) -> JSONResponse:
    """기본 응답에는 입력한 값이 들어간다. 이름과 알림 원문이 되돌아가거나 남지 않게 한다."""
    return JSONResponse({"detail": "입력한 내용을 다시 확인해 주세요."}, 422)


def address(request: Request) -> str:
    """접속한 주소. 이 맥 안의 Caddy나 cloudflared가 알려 준 주소만 uvicorn이 넣어 준다. IPv6은 한 집이 쓰는 묶음(/64)으로 센다."""
    host = request.client.host if request.client else ""
    try:
        found = ipaddress.ip_address(host)
    except ValueError:
        return host
    return str(ipaddress.ip_network((found, 64), strict=False)) if found.version == 6 else host


def hidden_address(request: Request, settings: Settings) -> str:
    """횟수를 셀 때 쓰는 값. 주소는 비밀 값으로 만든 해시로만 남는다."""
    secret = (settings.secrets_key or settings.face_key).encode()
    return hmac.digest(secret, f"login:{address(request)}".encode(), hashlib.sha256).hex()


def protect(app: FastAPI, rules: Rules, signed_in: Callable[[Request], bool] | None = None) -> None:
    """signed_in은 큰 파일을 받기 전에 로그인을 확인하는 함수."""
    if rules.secure and not rules.host:
        log.warning("앱의 주소(APP_URL, PUBLIC_URL)가 비어 있어 이 맥에서만 접속할 수 있습니다.")
    app.add_middleware(Guard, rules=rules, signed_in=signed_in)
    logging.getLogger("uvicorn.access").addFilter(_quiet)


def _quiet(record: logging.LogRecord) -> bool:
    """접속 기록 파일에 앨범과 신청의 링크, 검색한 이름을 남기지 않는다. 값은 uvicorn이 정한 (주소, 방법, 경로, 버전, 상태)."""
    if isinstance(record.args, tuple) and len(record.args) == 5:
        client, method, path, version, status = record.args
        path, asked, _ = str(path).partition("?")
        path = re.sub(r"(?<=/)[A-Za-z0-9_-]{20,}(?=/|$)", "…", path)
        record.args = (client, method, f"{path}?…" if asked else path, version, status)
    return True


class Guard:
    def __init__(self, app: ASGIApp, rules: Rules, signed_in: Callable[[Request], bool] | None = None) -> None:
        self._app = app
        self._rules = rules
        self._signed_in = signed_in
        camera = "(self)" if rules.camera else "()"
        self._headers = {
            **HEADERS,
            "Content-Security-Policy": rules.policy,
            "Permissions-Policy": f"camera={camera}, microphone=(), geolocation=(), payment=(), usb=(), serial=()",
        }
        if rules.secure:
            self._headers["Strict-Transport-Security"] = f"max-age={YEAR_S}"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self._app(scope, receive, send)
        started = False

        async def answer(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                self._mark(scope["path"], MutableHeaders(scope=message))
            await send(message)

        refusal = self._refusal(scope) or await self._stranger(scope)
        if refusal is not None:
            return await refusal(scope, receive, answer)
        try:
            await self._app(scope, self._counted(scope["path"], receive), answer)
        except Exception:
            if not started:
                await JSONResponse({"detail": "서버에서 처리하지 못했습니다. 잠시 후 다시 시도해 주세요."}, 500)(scope, receive, answer)
            raise  # 까닭은 맥의 기록 파일에만 남는다.

    def _mark(self, path: str, headers: MutableHeaders) -> None:
        for name, value in self._headers.items():
            headers.setdefault(name, value)
        if path.startswith(("/api/", "/maintenance/")):
            headers.setdefault("Cache-Control", PRIVATE)

    def _refusal(self, scope: Scope) -> Response | None:
        headers, rules = Headers(scope=scope), self._rules
        name = self._host(scope, headers)
        if name is None:
            return _no(400, "등록되지 않은 주소입니다.")
        if rules.church_only and not _inside(scope, headers):
            return _no(403, "교회 와이파이에서만 열 수 있습니다.")
        if rules.secure and name not in LOOPBACK and scope["scheme"] != "https":
            if scope["method"] not in ("GET", "HEAD"):
                return _no(403, "주소를 https로 시작해 주세요.")
            return RedirectResponse(Request(scope).url.replace(scheme="https", netloc=rules.host), 308)
        if scope["path"] == "/robots.txt":
            return PlainTextResponse("User-agent: *\nDisallow: /\n")
        if scope["method"] not in READING and not self._from_here(headers):
            return _no(403, "다른 사이트에서 보낸 요청은 처리하지 않습니다.")
        size = headers.get("content-length", "0")
        if not size.isdecimal() or int(size) > rules.limit(scope["path"]):
            return _too_large()
        return None

    async def _stranger(self, scope: Scope) -> Response | None:
        """큰 파일은 로그인한 사람에게만 받는다. FastAPI는 파일을 모두 받은 뒤에 로그인을 확인하므로 여기서 먼저 본다."""
        size = Headers(scope=scope).get("content-length")
        if self._signed_in is None or scope["method"] in READING or self._rules.limit(scope["path"]) <= SMALL:
            return None
        if size is not None and int(size) <= SMALL or await run_in_threadpool(self._signed_in, Request(scope)):
            return None
        return JSONResponse({"detail": "로그인이 필요합니다."}, 401, {"Connection": "close"})

    def _host(self, scope: Scope, headers: Headers) -> str | None:
        """이 서버가 답하는 이름이면 그 이름. 다른 이름을 붙인 사이트가 이 서버의 답을 읽지 못하게 한다."""
        try:
            [value] = headers.getlist("host")
            name = urlsplit(f"//{value}").hostname or ""
        except ValueError:
            return None
        if self._rules.host and name == self._rules.host:
            return name
        if self._rules.secure:
            # 이 맥 안에서 상태를 확인할 때만 쓰는 이름이다.
            return name if name in LOOPBACK and _of(scope) is not None and _of(scope).is_loopback else None  # type: ignore[union-attr]
        # 개발 서버. 인터넷의 이름은 받지 않는다.
        return name if name and ("." not in name or name.endswith(".local") or _ip(name) is not None) else None

    def _from_here(self, headers: Headers) -> bool:
        """바꾸는 요청이 이 앱의 화면에서 왔는지. 브라우저가 아닌 방송실 도우미와 아이폰 단축어는 두 표시를 모두 보내지 않는다."""
        site, origin = headers.get("sec-fetch-site"), headers.get("origin")
        if site is not None:
            return site in ("same-origin", "none")
        if origin is None:
            return True
        sent = urlsplit(origin)
        return sent.netloc == headers["host"] and (sent.scheme == "https" or not self._rules.secure)

    def _counted(self, path: str, receive: Receive) -> Receive:
        """크기를 미리 알리지 않은 요청도 받으면서 센다."""
        most, taken = self._rules.limit(path), 0

        async def counted() -> Message:
            nonlocal taken
            message = await receive()
            taken += len(message.get("body", b""))
            if taken > most:
                raise HTTPException(413, TOO_LARGE)
            return message

        return counted


TOO_LARGE = "보내는 자료가 너무 큽니다. 크기를 줄여 다시 보내 주세요."


def _no(status: int, detail: str) -> Response:
    return JSONResponse({"detail": detail}, status)


def _too_large() -> Response:
    # 남은 자료를 받지 않고 연결을 끊는다.
    return JSONResponse({"detail": TOO_LARGE}, 413, {"Connection": "close"})


def _ip(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def _of(scope: Scope) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    return _ip(scope["client"][0]) if scope.get("client") else None


def _inside(scope: Scope, headers: Headers) -> bool:
    """'교회 안에서만'으로 설치한 서버의 두 번째 확인. 첫 번째는 Caddy가 한다. Cloudflare를 거친 접속은 주소와 관계없이 밖으로 본다."""
    if any(name.startswith("cf-") for name in headers):
        return False
    here = _of(scope)
    # 이 맥에서 곧바로 온 것은 상태 확인이다. 앞에 다른 서버가 있으면 그 서버가 알려 준 주소가 들어 있다.
    return here is not None and (here.is_loopback or any(here in ipaddress.ip_network(network) for network in CHURCH_NETWORKS))
