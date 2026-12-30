from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app.kakao import Kakao
from conftest import PASSWORD, World

CALLBACK = "https://app.test/api/kakao/callback"


def answer(request: httpx.Request) -> httpx.Response:
    """code가 곧 카카오 회원번호인 가상의 카카오."""
    if request.url.path == "/oauth/token":
        form = parse_qs(request.content.decode())
        assert form["client_secret"] == ["secret"] and form["redirect_uri"] == [CALLBACK]
        if form["code"] == ["expired"]:
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(200, json={"access_token": form["code"][0]})
    assert str(request.url) == "https://kapi.kakao.com/v2/user/me"
    return httpx.Response(200, json={"id": int(request.headers["authorization"].split()[1])})


@pytest.fixture
def browser(world: World):
    world.client("kim", role="teacher")
    world.client("lee", role="teacher")
    kakao = Kakao(httpx.Client(transport=httpx.MockTransport(answer)), "key", "secret", CALLBACK)

    def open_browser(login_id: str | None = None) -> TestClient:
        client = world.visitor(kakao)
        client.follow_redirects = False
        if login_id:
            assert client.post("/api/login", json={"login_id": login_id, "password": PASSWORD}).status_code == 200
        return client

    return open_browser


def state_of(url: str) -> str:
    assert url.startswith("https://kauth.kakao.com/oauth/authorize?")
    return parse_qs(urlparse(url).query)["state"][0]


def come_back(client: TestClient, state: str, code: str = "77") -> str:
    return client.get("/api/kakao/callback", params={"state": state, "code": code}).headers["location"]


def link(client: TestClient, code: str = "77") -> str:
    return come_back(client, state_of(client.post("/api/me/kakao", json={"password": PASSWORD}).json()["url"]), code)


def log_in(client: TestClient, code: str = "77") -> str:
    return come_back(client, state_of(client.get("/api/kakao/start").headers["location"]), code)


def test_only_linked_teachers_can_log_in(browser) -> None:
    stranger = browser()
    assert log_in(stranger) == "/#/login/unlinked"
    assert stranger.get("/api/me").status_code == 401
    kim = browser("kim")
    assert link(kim) == "/#/settings/kakao-linked"
    assert kim.get("/api/me/kakao").json() == {"linked": True}
    phone = browser()
    assert log_in(phone) == "/#/"
    assert phone.get("/api/me").json()["name"] == "kim 선생님"
    kim.delete("/api/me/kakao")
    assert log_in(browser()) == "/#/login/unlinked"


def test_one_kakao_account_belongs_to_one_teacher(browser) -> None:
    link(browser("kim"))
    assert link(browser("lee")) == "/#/settings/kakao-taken"
    phone = browser()
    log_in(phone)
    assert phone.get("/api/me").json()["name"] == "kim 선생님"


def test_a_link_started_elsewhere_or_used_twice_is_refused(browser) -> None:
    kim, attacker = browser("kim"), browser("lee")
    state = state_of(attacker.post("/api/me/kakao", json={"password": PASSWORD}).json()["url"])
    assert come_back(kim, state) == "/#/login/failed"
    assert come_back(attacker, state) == "/#/settings/kakao-linked"
    attacker.cookies.set("jw_kakao", state)
    assert come_back(attacker, state) == "/#/login/failed"


def test_kakao_trouble_and_cancel_do_not_log_in(browser) -> None:
    phone = browser()
    assert log_in(phone, "expired") == "/#/login/failed"
    state = state_of(phone.get("/api/kakao/start").headers["location"])
    cancelled = phone.get("/api/kakao/callback", params={"state": state, "error": "access_denied"})
    assert cancelled.headers["location"] == "/#/login/failed"
    assert phone.get("/api/me").status_code == 401


def test_church_without_kakao_shows_no_button(world: World, browser) -> None:
    assert world.visitor().get("/api/church").json()["kakao_login"] is False
    assert browser().get("/api/church").json()["kakao_login"] is True


def test_kakao_does_not_open_the_teacher_screen_from_the_student_screen(browser) -> None:
    kim = browser("kim")
    link(kim)
    kim.post("/api/student-screen")
    assert kim.get("/api/kakao/start").headers["location"] == "/"
    assert kim.get("/api/me").json()["role"] == "tablet"
