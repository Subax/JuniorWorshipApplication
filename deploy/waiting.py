"""앱이 멈춘 동안 같은 주소에서 안내 화면과 진행 상황을 보여 준다. 점검이 끝나면 스스로 종료한다.

진행 상황을 볼 수 있는 사람인지는 도우미가 쿠키로 확인한다. 여기서는 점검 중이라는 것만 알려 준다.
업데이트 도중에도 동작하도록 파이썬 기본 기능만 쓴다: waiting.py <점검 파일> <주소> <포트> <도우미 포트>
"""

import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="refresh" content="5"><meta name="robots" content="noindex, nofollow, noarchive"><title>점검 중</title>
<body style="margin:0;min-height:100vh;display:grid;place-content:center;text-align:center;background:#f3faf2;color:#14351a;font-family:system-ui">
<h1>잠시 점검하고 있습니다</h1><p>끝나면 이 화면에서 앱이 자동으로 열립니다.</p></body></html>"""

# 앱의 보안 표시(app/guard.py) 중 이 화면에 필요한 것
SAFE = {
    "Cache-Control": "private, no-store",
    "Content-Security-Policy": "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
}


def main(hold: str, host: str, port: str, updater: str) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    class Waiting(BaseHTTPRequestHandler):
        server_version, sys_version = "waiting", ""
        timeout = 30

        def do_GET(self) -> None:
            if not self.path.startswith("/maintenance/"):
                return self.answer(503, "text/html; charset=utf-8", PAGE.encode())
            request = urllib.request.Request(f"http://127.0.0.1:{updater}{self.path}", headers={"Cookie": self.headers.get("Cookie", "")})
            try:
                with opener.open(request, timeout=30) as found:
                    self.answer(found.status, found.headers["Content-Type"], found.read())
            except urllib.error.HTTPError as error:
                self.answer(error.code, error.headers["Content-Type"], error.read())
            except OSError:
                self.answer(503, "text/html; charset=utf-8", PAGE.encode())

        def do_POST(self) -> None:
            self.answer(503, "application/json", '{"detail": "점검 중입니다. 잠시 후 다시 시도해 주세요."}'.encode())

        do_PUT = do_DELETE = do_POST

        def answer(self, status: int, kind: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            for name, value in SAFE.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            pass

    parent = os.getppid()
    server = ThreadingHTTPServer((host, int(port)), Waiting)
    server.timeout = 0.5
    while os.path.exists(hold) and os.getppid() == parent:
        server.handle_request()


main(*sys.argv[1:])
