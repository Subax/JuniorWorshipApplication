"""모든 요청이 거치는 확인: 주소 이름, 접속 범위, 다른 사이트의 요청, 크기, 보안 표시, 검색 차단."""

import io
import logging
import re
from collections.abc import Iterator
from dataclasses import replace

import pytest
from fastapi import UploadFile
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import guard, preferences
from app.api import create_app, make_services
from app.api_albums import create_public_app
from app.config import BACKEND
from conftest import PASSWORD, FakeLinks, World
from outside_help import HOST, account, come_in, device, newcomer, open_to_the_world, try_login

PUBLIC = "album.church.test"


@pytest.fixture
def outside(world: World) -> World:
    open_to_the_world(world)
    world.settings = replace(world.settings, public_url=f"https://{PUBLIC}")
    return world


def behind_proxy(world: World, peer: str, scheme: str = "http") -> TestClient:
    """운영과 같이 uvicorn이 전달받은 주소를 해석한다. peer는 앱에 직접 연결한 상대."""
    app = device(world).app
    return TestClient(ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1"), base_url=f"{scheme}://{HOST}", client=(peer, 50000))  # type: ignore[arg-type]


# 접속 범위와 주소


def test_only_the_registered_name_is_answered(outside: World) -> None:
    phone = device(outside)
    assert phone.get("/api/church").status_code == 200
    for host in ("evil.test", f"{HOST}.evil.test", PUBLIC, "192.168.0.5", "127.0.0.1", "localhost", "", f"{HOST}@evil.test", "[::1", "a b"):
        answer = phone.get("/api/church", headers={"host": host})
        assert (answer.status_code, "뉴사운드" in answer.text) == (400, False), host
    # 상태 확인은 이 맥 안에서만 숫자 주소로 한다.
    inside = TestClient(phone.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
    assert inside.get("/api/church").status_code == 200


def test_the_dev_server_opens_by_any_local_name(world: World) -> None:
    visitor = world.visitor()
    for host, wanted in (("localhost:8000", 200), ("192.168.0.5:8000", 200), ("mini.local:8000", 200), ("[fe80::1]:8000", 200), ("rebind.evil.test", 400)):
        assert visitor.get("/api/church", headers={"host": host}).status_code == wanted, host


def test_plain_http_is_moved_to_https(outside: World) -> None:
    phone = behind_proxy(outside, "127.0.0.1")
    moved = phone.get("/api/church?x=1", headers={"x-forwarded-proto": "http", "x-forwarded-for": "203.0.113.9"}, follow_redirects=False)
    assert (moved.status_code, moved.headers["location"]) == (308, f"https://{HOST}/api/church?x=1")
    assert phone.post("/api/login", json={}, headers={"x-forwarded-proto": "http"}).status_code == 403
    secure = phone.get("/api/church", headers={"x-forwarded-proto": "https", "x-forwarded-for": "203.0.113.9"})
    assert secure.status_code == 200 and secure.headers["strict-transport-security"] == "max-age=31536000"


@pytest.mark.parametrize("forged", ["192.168.0.7", "127.0.0.1", "10.0.0.1, 127.0.0.1"])
def test_a_church_only_server_does_not_believe_a_claimed_address(outside: World, forged: str) -> None:
    outside.settings = replace(outside.settings, access="church")
    secure = {"x-forwarded-proto": "https"}
    # 앱 앞의 Caddy는 받은 값을 버리고 실제 주소를 적는다. cloudflared는 받은 값의 뒤에 실제 주소를 붙인다.
    through = behind_proxy(outside, "127.0.0.1")
    assert through.get("/api/church", headers={**secure, "x-forwarded-for": "192.168.0.7"}).status_code == 200
    assert through.get("/api/church", headers={**secure, "x-forwarded-for": f"{forged}, 203.0.113.9"}).status_code == 403
    # 앱에 직접 연결한 상대가 적은 값은 읽지 않는다.
    assert behind_proxy(outside, "203.0.113.9", "https").get("/api/church", headers={"x-forwarded-for": forged}).status_code == 403
    # Cloudflare를 거친 접속은 주소가 무엇이든 밖에서 온 것이다.
    for header in ("cf-connecting-ip", "cf-ray"):
        assert through.get("/api/church", headers={**secure, "x-forwarded-for": "192.168.0.7", header: "192.168.0.7"}).status_code == 403


def test_a_claimed_address_does_not_reset_the_login_limit(outside: World) -> None:
    for number in range(5):
        client = behind_proxy(outside, "127.0.0.1")
        headers = {"x-forwarded-proto": "https", "x-forwarded-for": f"10.9.9.{number}, 203.0.113.9"}
        client.post("/api/login", json={"login_id": f"guess{number}", "password": "x"}, headers=headers)
    with outside.pool.connection() as conn:
        counted = conn.execute("select login_id from login_failures where login_id like ':address:%' group by login_id").fetchall()
    assert len(counted) == 1


def test_no_address_is_trusted_with_permissions() -> None:
    """접속한 주소를 읽는 곳은 횟수 세기와 '교회 안에서만'의 두 번째 확인뿐이다."""
    reading = {path.name for path in (BACKEND / "app").glob("*.py") if re.search(r"client\.host|scope\[\"client\"\]|x-forwarded|remote_ip|cf-", path.read_text())}
    assert reading <= {"guard.py", "install.py", "deps.py"}


# 다른 사이트의 요청


@pytest.mark.parametrize(
    ("headers", "allowed"),
    [
        ({"sec-fetch-site": "same-origin", "origin": f"https://{HOST}"}, True),
        ({"origin": f"https://{HOST}"}, True),
        ({}, True),  # 방송실 도우미와 아이폰 단축어
        ({"sec-fetch-site": "cross-site", "origin": "https://evil.test"}, False),
        ({"sec-fetch-site": "same-site", "origin": f"https://{PUBLIC}"}, False),
        ({"origin": "https://evil.test"}, False),
        ({"origin": f"http://{HOST}"}, False),
        ({"origin": f"https://{HOST}.evil.test"}, False),
        ({"origin": "null"}, False),
    ],
)
def test_changes_come_only_from_our_own_screens(outside: World, headers: dict[str, str], allowed: bool) -> None:
    desk = newcomer(outside, "boss", "admin")
    for method, path in (("POST", "/api/classes"), ("PUT", "/api/me/screen"), ("DELETE", "/api/me/kakao")):
        answer = desk.request(method, path, json={"name": "하늘반", "text_size": "large"}, headers=headers)
        assert (answer.status_code != 403) == allowed, answer.text
    # 다른 사이트가 자기 계정으로 로그인시키는 것도 막는다.
    assert (device(outside).post("/api/login", json={"login_id": "x", "password": "x"}, headers=headers).status_code != 403) == allowed


# 크기


def test_large_requests_are_refused_before_they_are_read(outside: World) -> None:
    desk = newcomer(outside, "boss", "admin")
    limit = guard.SMALL
    assert desk.post("/api/classes", content=b"x", headers={"content-length": str(limit + 1)}).status_code == 413

    def pieces(total: int) -> Iterator[bytes]:
        """크기를 알리지 않고 나누어 보낸다."""
        for _ in range(total // 100_000 + 1):
            yield b"x" * 100_000

    for path in ("/api/classes", "/api/login", "/maintenance/jobs"):
        assert desk.post(path, content=pieces(limit)).status_code == 413, path
    assert desk.post("/api/settings/pictures?kind=logo", content=pieces(guard.UPLOAD), headers={"content-type": "multipart/form-data; boundary=x"}).status_code == 413


def test_every_upload_has_room_and_nothing_else_does(world: World) -> None:
    app = world.visitor().app
    uploads = {
        str(route.path) for route in iter_route_contexts(app.routes)  # type: ignore[attr-defined]
        if isinstance(route.original_route, APIRoute) and any("UploadFile" in str(field.field_info.annotation) for field in route.original_route.dependant.body_params)
    }
    assert {path for path in uploads if guard.work_limit(path) == guard.UPLOAD} == {
        "/api/settings/pictures", "/api/students/import/preview",
        "/api/orders/deposits/file", "/api/events/{event_id}/receipts", "/api/calendar/imports/files",
    }
    # 원고 파일은 100KB까지이고 카메라 장면은 화면에서 줄여 보내므로 작은 한도로 충분하다.
    assert all(any(word in path for word in ("caption", "manuscript", "frames")) for path in uploads if guard.work_limit(path) == guard.SMALL)
    assert guard.work_limit("/api/login") == guard.work_limit("/api/devices/register") == guard.work_limit("/api/studio/register") == guard.SMALL


# 보안 표시와 검색 차단


def test_every_answer_carries_the_safety_headers(outside: World, tmp_path: object) -> None:
    from pathlib import Path

    folder = Path(str(tmp_path))
    (folder / "index.html").write_text("<!doctype html>")
    (folder / "photo.jpg").write_bytes(b"x")
    work = create_app(outside.settings, outside.pool, FakeLinks(outside.drive, outside.events), None, folder)
    public = create_public_app(make_services(outside.settings, None, None), outside.album_pool, outside.order_pool, folder)
    for app, host in ((work, HOST), (public, PUBLIC)):
        client = TestClient(app, base_url=f"https://{host}", client=("203.0.113.9", 1))
        for path in ("/", "/photo.jpg", "/api/church", "/api/me", "/nothing", "/api/album/x/open"):
            answer = client.get(path)
            assert answer.headers["x-robots-tag"] == "noindex, nofollow, noarchive", path
            assert answer.headers["x-content-type-options"] == "nosniff" and answer.headers["x-frame-options"] == "DENY"
            assert answer.headers["referrer-policy"] == "strict-origin-when-cross-origin"
            assert "camera=(self)" in answer.headers["permissions-policy"] if host == HOST else "camera=()" in answer.headers["permissions-policy"]
            policy = answer.headers["content-security-policy"]
            # 얼굴 각도를 재는 계산기(WebAssembly)만 허용한다. 글자를 코드로 실행하는 unsafe-eval과 다르며, 신청 화면에는 없다.
            assert ("'wasm-unsafe-eval'" in policy) == (host == HOST)
            assert "unsafe" not in policy.replace("'wasm-unsafe-eval'", "") and (host != HOST or "connect-src 'self';" in policy)
            assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy
            assert (answer.headers.get("cache-control") == "private, no-store") == path.startswith("/api/"), path
        assert client.get("/robots.txt").text == "User-agent: *\nDisallow: /\n"
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
        # 거절한 답에도 같은 표시가 붙는다.
        assert "x-robots-tag" in client.get("/", headers={"host": "evil.test"}).headers


def test_an_inner_error_says_nothing(outside: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("비밀 정보")

    monkeypatch.setattr("app.api_logins.logins.known", broken)
    client = TestClient(device(outside).app, base_url=f"https://{HOST}", client=("203.0.113.9", 1), raise_server_exceptions=False)
    answer = client.post("/api/login", json={"login_id": "x", "password": "x"})
    assert (answer.status_code, answer.json()) == (500, {"detail": "서버에서 처리하지 못했습니다. 잠시 후 다시 시도해 주세요."})
    assert answer.headers["x-content-type-options"] == "nosniff"


def test_bad_values_are_not_echoed(outside: World) -> None:
    phone = device(outside)
    secret = "typed-secret-value"
    for body in ({"login_id": secret, "password": [secret]}, {"login_id": f"{secret}\x00", "password": "x"}):
        answer = phone.post("/api/login", json=body)
        assert answer.status_code == 422 and secret not in answer.text
    desk = newcomer(outside, "boss", "admin")
    assert desk.get("/api/photos?by=date&key=%00").status_code == 422


def test_before_login_only_the_church_name_is_shown(outside: World) -> None:
    desk = newcomer(outside, "boss", "admin")
    desk.put("/api/settings/modules", json={"on": ["orders", "care"]})
    for client in (device(outside), TestClient(create_public_app(make_services(outside.settings, None, None), outside.album_pool, outside.order_pool), base_url=f"https://{PUBLIC}")):
        shown = client.get("/api/church").json()
        assert (shown["motto"], shown["grades"], shown["modules"], shown["face_login"]) == (None, [], [], False)
        assert shown["name"] == "뉴사운드교회" and set(shown) == set(desk.get("/api/church").json())
    assert desk.get("/api/church").json()["modules"] == ["care", "orders"]


def test_the_share_script_is_the_only_foreign_file() -> None:
    share = (BACKEND.parent / "frontend/src/screens/orders/Share.tsx").read_text()
    assert f'"{guard.KAKAO_SHARE}"' in share
    assert re.findall(r"https://\S+", guard.PUBLIC_POLICY) == []
    for page in ("index.html", "tablet.html"):
        text = (BACKEND.parent / "frontend" / page).read_text()
        assert '<meta name="robots" content="noindex, nofollow, noarchive" />' in text
        assert not re.search(r"<script(?![^>]*src=)|<style|\son\w+=", text)


def test_the_photo_answers_are_never_kept(outside: World) -> None:
    from conftest import picture

    outside.drive.put("261220", "a", picture(0))
    outside.sync()
    desk = newcomer(outside, "boss", "admin")
    [photo] = desk.get("/api/photos?by=date&key=261220").json()
    assert desk.get(f"/api/photos/{photo['id']}/thumb.jpg").headers["cache-control"] == "private, no-store"


def test_only_the_print_page_may_carry_its_own_style(world: World) -> None:
    admin = world.client()
    admin.put("/api/settings/modules", json={"on": ["weekly"]})
    page = admin.get("/api/weekly/print", params={"sunday": "2026-12-20"})
    assert page.status_code == 200 and "<style>" in page.text
    policy = page.headers["content-security-policy"]
    assert "default-src 'none'" in policy and "script-src" not in policy and "frame-ancestors 'none'" in policy


# 기록 파일


def test_the_log_file_keeps_no_links_names_or_searches(outside: World) -> None:
    """uvicorn은 요청한 주소를 그대로 적는다. 앨범과 신청의 링크, 검색한 이름은 남지 않아야 한다."""
    device(outside)
    log = logging.getLogger("uvicorn.access")
    link = "Zx3-virtual_link_value_0123456789"

    def written(path: str) -> str:
        record = log.makeRecord(log.name, logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("203.0.113.9:0", "GET", path, "1.1", 200), None)
        assert log.filter(record)
        return record.getMessage()

    assert written(f"/api/album/{link}/open") == '203.0.113.9:0 - "GET /api/album/…/open HTTP/1.1" 200'
    assert written(f"/api/my-order/{link}").endswith('/api/my-order/… HTTP/1.1" 200')
    assert written("/api/wiki/search?q=%EA%B0%80%EC%83%81") == '203.0.113.9:0 - "GET /api/wiki/search?… HTTP/1.1" 200'
    assert "/api/students/12/album" in written("/api/students/12/album") and "/assets/index-a1b2c3d4e5f6.js" in written("/assets/index-a1b2c3d4e5f6.js")


def test_the_tablet_can_send_four_full_frames(world: World) -> None:
    """장면 네 장이 모두 허용한 크기에 가까워도 요청 한도에 걸리지 않는다. 사진이 아닌 자료라 422로 답한다."""
    frames = [("photos", ("frame.jpg", b"x" * 299_000, "image/jpeg"))] * 4
    assert world.client().post("/api/tablet/identify", files=frames).status_code == 422
