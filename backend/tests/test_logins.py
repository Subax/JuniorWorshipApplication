"""새 기기 확인, 내 기기, 로그인 횟수 제한, 비밀번호 기준."""

import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import auth, create_admin, logins, passwords
from app.auth import MAX_FAILURES, MAX_FROM_ADDRESS
from conftest import PASSWORD, World
from outside_help import IPHONE, account, come_in, device, open_to_the_world, shared_code, try_login

WRONG = "wrong-virtual-password"
OWN = "own-virtual-password"
GALAXY = "Mozilla/5.0 (Linux; Android 15; SM-S938N) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/27.0 Chrome/125.0 Mobile Safari/537.36"


def sql(world: World, query: str) -> list[Any]:
    with world.pool.connection() as conn:
        done = conn.execute(query)  # type: ignore[arg-type]
        return done.fetchall() if done.description else []


@pytest.fixture
def outside(world: World) -> World:
    open_to_the_world(world)
    return world


# 새 기기 확인


def test_a_wrong_password_stops_before_the_code(outside: World) -> None:
    account(outside, "kim")
    phone = device(outside)
    for login_id in ("kim", "nobody"):
        refused = phone.post("/api/login", json={"login_id": login_id, "password": WRONG})
        assert (refused.status_code, refused.json()["detail"]) == (401, "아이디 또는 비밀번호가 맞지 않습니다.")
        assert "set-cookie" not in refused.headers
    code = shared_code(outside)
    assert phone.post("/api/login/code", json={"code": code}).status_code == 401

    assert try_login(phone, "kim") == (200, True)
    assert phone.get("/api/me").status_code == 401 and "jw_session" not in phone.cookies
    assert phone.post("/api/login/code", json={"code": f"{code[:4]} {code[4:]}"}).status_code == 200
    assert phone.get("/api/me").json()["name"] == "kim 선생님"
    # 다음부터는 비밀번호만 입력한다. 다른 기기는 다시 확인한다.
    phone.post("/api/logout")
    assert try_login(phone, "kim") == (200, False)
    assert phone.get("/api/me").status_code == 200
    assert try_login(device(outside), "kim") == (200, True)


def test_a_phone_that_capitalizes_the_id_still_gets_in(outside: World) -> None:
    """휴대폰 자판은 첫 글자를 대문자로 바꾸고 뒤에 빈칸을 붙인다."""
    account(outside, "kim")
    phone = device(outside)
    assert try_login(phone, "Kim ") == (200, True)
    assert phone.post("/api/login/code", json={"code": shared_code(outside)}).status_code == 200
    phone.post("/api/logout")
    assert try_login(phone, "KIM") == (200, False)
    # 대소문자를 바꿔 가며 입력해도 틀린 횟수는 함께 센다.
    guesser = device(outside, "198.51.100.7")
    assert [try_login(guesser, login_id, WRONG)[0] for login_id in ("kim", "Kim", "KIM", "kIm", "kiM")] == [401] * 5
    assert "잠겼습니다" in guesser.post("/api/login", json={"login_id": "KIm", "password": PASSWORD}).json()["detail"]
    boss = account(outside, "boss", "admin")
    made = {"login_id": "Kim", "name": "가상", "password": OWN, "my_password": PASSWORD}
    assert come_in(outside, "boss").post("/api/teachers", json=made).status_code == 409 and boss


def test_everyone_shares_one_code_for_ten_minutes(outside: World) -> None:
    for login_id in ("kim", "lee"):
        account(outside, login_id)
    phone, desk = come_in(outside, "kim"), come_in(outside, "lee")
    sql(outside, "delete from login_codes")
    first = phone.post("/api/me/devices/code").json()
    assert first["minutes"] == 10 and 595 <= first["seconds"] <= 600
    # 2분 뒤에 다른 선생님이 눌러도 같은 번호와 8분 남은 시간이 나온다.
    sql(outside, "update login_codes set expires_at = expires_at - interval '2 minutes'")
    second = desk.post("/api/me/devices/code").json()
    assert second["code"] == first["code"] and 475 <= second["seconds"] <= 480
    # 한 번호로 여러 선생님이 여러 기기에서 들어온다.
    for login_id in ("kim", "lee", "kim"):
        try_login(new := device(outside), login_id)
        assert new.post("/api/login/code", json={"code": first["code"]}).status_code == 200
    # 시간이 지나면 쓸 수 없고 새 번호가 나온다.
    try_login(late := device(outside), "kim")
    sql(outside, "update login_codes set expires_at = now()")
    assert late.post("/api/login/code", json={"code": first["code"]}).status_code == 401
    third = desk.post("/api/me/devices/code").json()
    assert third["code"] != first["code"] and third["seconds"] >= 595
    assert late.post("/api/login/code", json={"code": third["code"]}).status_code == 200
    assert device(outside).post("/api/me/devices/code").status_code == 401


def test_wrong_codes_lock_only_that_teacher_at_that_address(outside: World) -> None:
    for login_id in ("kim", "lee"):
        account(outside, login_id)
    code = shared_code(outside)
    wrong = "00000000" if code != "00000000" else "11111111"

    def enter(client: TestClient, typed: str) -> Any:
        return client.post("/api/login/code", json={"code": typed})

    guesser = device(outside, "198.51.100.7")
    try_login(guesser, "kim")
    assert [enter(guesser, wrong).status_code for _ in range(MAX_FAILURES)] == [401] * MAX_FAILURES
    # 처음부터 다시 로그인해도 풀리지 않는다.
    assert try_login(guesser, "kim") == (200, True)
    assert "잠겼습니다" in enter(guesser, code).json()["detail"]
    # 같은 번호를 쓰는 다른 선생님과 다른 곳의 본인은 그대로 들어온다.
    try_login(guesser, "lee")
    assert enter(guesser, code).status_code == 200
    try_login(phone := device(outside), "kim")
    assert enter(phone, code).status_code == 200


def test_my_other_devices_hear_about_a_new_login(outside: World) -> None:
    for login_id in ("kim", "lee"):
        account(outside, login_id)
    phone, other = come_in(outside, "kim"), come_in(outside, "lee")
    url = "/api/me/devices/waiting"
    assert phone.get(url).json() == {"waiting": None}
    laptop = device(outside, "198.51.100.7", agent="Mozilla/5.0 (Windows NT 10.0) Chrome/140.0")
    try_login(laptop, "kim", WRONG)
    assert phone.get(url).json() == {"waiting": None}
    try_login(laptop, "kim")
    try_login(laptop, "kim")
    assert phone.get(url).json()["waiting"]["device"].startswith("윈도")
    assert other.get(url).json() == {"waiting": None}
    assert laptop.get(url).status_code == 401
    laptop.post("/api/login/code", json={"code": shared_code(outside)})
    assert phone.get(url).json() == {"waiting": None}


def test_a_waiting_device_expires(outside: World) -> None:
    account(outside, "kim")
    try_login(phone := device(outside), "kim")
    sql(outside, "update login_waits set expires_at = now()")
    assert phone.post("/api/login/code", json={"code": shared_code(outside)}).status_code == 401


def test_guessing_a_code_all_at_once_still_gets_five_tries(outside: World) -> None:
    kim = account(outside, "kim")
    phone = device(outside)
    try_login(phone, "kim")
    asked = [threading.Thread(target=lambda: phone.post("/api/login/code", json={"code": "12345678"})) for _ in range(12)]
    for thread in asked:
        thread.start()
    for thread in asked:
        thread.join()
    [tried] = sql(outside, f"select count(*)::int as n from login_failures where login_id = ':code:{kim}'")
    assert 1 <= tried["n"] <= MAX_FAILURES


def test_the_mac_makes_the_first_code(outside: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    boss = account(outside, "boss", "admin")
    with outside.pool.connection() as conn:
        shown = create_admin.make_code(conn)
    code = shown.splitlines()[0].split(": ")[1]
    phone = device(outside)
    try_login(phone, "boss")
    assert phone.post("/api/login/code", json={"code": code}).status_code == 200
    assert phone.get("/api/me").json()["id"] == boss
    # 짐작하기 쉬운 비밀번호는 다시 묻는다.
    answers = iter(["third", "가상 관리자"])
    typed = iter(["password1234", "third-virtual-door", OWN])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(create_admin, "getpass", lambda _: next(typed))
    with outside.pool.connection() as conn:
        create_admin.register(conn)
    assert "흔한 단어" in (said := capsys.readouterr().out) and "아이디를 넣을 수 없습니다" in said
    assert try_login(device(outside), "third", OWN) == (200, True)


@pytest.mark.parametrize("changes", [{"secure_cookies": False, "app_url": ""}, {"access": "church"}])
def test_the_dev_server_and_a_church_only_server_do_not_ask(outside: World, changes: dict[str, Any]) -> None:
    outside.settings = replace(outside.settings, **changes)
    account(outside, "kim")
    phone = device(outside, "192.168.0.7") if "access" in changes else outside.visitor()
    assert try_login(phone, "kim") == (200, False)
    page = phone.get("/api/me/devices").json()
    assert (page["asks"], len(page["devices"])) == (False, 1)
    assert phone.get("/api/todos").json() == []


def test_a_shared_browser_remembers_both_teachers(outside: World) -> None:
    kim, lee = account(outside, "kim"), account(outside, "lee")
    shared = come_in(outside, "kim")
    planted = shared.cookies["jw_device"]
    try_login(shared, "lee")
    shared.post("/api/login/code", json={"code": shared_code(outside)})
    # 새 값으로 바뀌므로 다른 사람이 미리 심어 둔 값은 쓸모가 없어진다.
    assert shared.cookies["jw_device"] != planted
    assert try_login(shared, "kim") == try_login(shared, "lee") == (200, False)
    thief = device(outside)
    thief.cookies.set("jw_device", planted, domain="app.church.test")
    assert try_login(thief, "kim") == try_login(thief, "lee") == (200, True)


def test_a_login_from_before_this_feature_keeps_working(outside: World) -> None:
    kim = account(outside, "kim")
    phone = come_in(outside, "kim")
    sql(outside, "update sessions set device_id = null")
    sql(outside, "delete from login_devices")
    phone.cookies.delete("jw_device")
    assert phone.get("/api/me").status_code == 200
    assert [each["here"] for each in phone.get("/api/me/devices").json()["devices"]] == [True]
    phone.post("/api/logout")
    assert try_login(phone, "kim") == (200, False)


def test_cookies_stay_out_of_reach(outside: World) -> None:
    kim = account(outside, "kim")
    phone = device(outside)
    asked = phone.post("/api/login", json={"login_id": "kim", "password": PASSWORD}).headers.get_list("set-cookie")
    done = phone.post("/api/login/code", json={"code": shared_code(outside)}).headers.get_list("set-cookie")
    kept = {line.split("=")[0]: line.lower() for line in [*asked, *done] if "max-age=0" not in line.lower()}
    assert set(kept) == {"jw_wait", "jw_device", "jw_session"}
    assert all("; httponly" in line and "; secure" in line and "samesite=" in line for line in kept.values())
    assert "samesite=strict" in kept["jw_session"] and f"max-age={90 * 86400};" in kept["jw_device"]
    # 앱을 열 때마다 기억하는 기간이 늘어난다.
    sql(outside, "update login_devices set expires_at = now() + interval '3 days'")
    sql(outside, "update sessions set seen_at = now() - interval '1 day'")
    assert f"max-age={90 * 86400};" in phone.get("/api/me").headers["set-cookie"].lower()
    assert sql(outside, "select expires_at > now() + interval '89 days' as kept from login_devices") == [{"kept": True}]
    sql(outside, "update login_devices set expires_at = now()")
    assert try_login(phone, "kim") == (200, True)


# 내 기기


def test_a_teacher_sees_and_closes_their_own_devices(outside: World) -> None:
    kim, lee = account(outside, "kim"), account(outside, "lee")
    phone, laptop, other = come_in(outside, "kim"), come_in(outside, "kim", agent=GALAXY), come_in(outside, "lee")
    listed = phone.get("/api/me/devices").json()["devices"]
    assert [(each["name"], each["here"], each["logged_in"]) for each in listed] == [
        ("아이폰 사파리", True, True), ("안드로이드 휴대폰 삼성 인터넷", False, True),
    ]
    assert "token" not in str(listed)
    assert other.delete(f"/api/me/devices/{listed[1]['id']}").status_code == 404
    assert laptop.get("/api/me").status_code == 200
    assert phone.delete(f"/api/me/devices/{listed[1]['id']}").status_code == 200
    assert (laptop.get("/api/me").status_code, phone.get("/api/me").status_code) == (401, 200)
    assert try_login(laptop, "kim") == (200, True)


def test_every_device_can_be_logged_out_at_once(outside: World) -> None:
    kim, boss = account(outside, "kim"), account(outside, "boss", "admin")
    phone, laptop, desk = come_in(outside, "kim"), come_in(outside, "kim"), come_in(outside, "boss")
    assert phone.post("/api/me/logout-everywhere").status_code == 200
    assert {client.get("/api/me").status_code for client in (phone, laptop)} == {401}
    # 지금 쓰던 기기만 비밀번호로 다시 들어온다.
    assert try_login(phone, "kim") == (200, False) and try_login(laptop, "kim") == (200, True)

    assert phone.post(f"/api/teachers/{boss}/logout").status_code == 403
    assert desk.post(f"/api/teachers/{boss}/logout").status_code == 409
    assert desk.post(f"/api/teachers/{kim}/logout").status_code == 200
    assert phone.get("/api/me").status_code == 401 and try_login(phone, "kim") == (200, True)
    assert desk.get("/api/me").status_code == 200

    # 사용을 중지하면 기억한 기기도 함께 사라진다.
    phone = come_in(outside, "kim")
    desk.post(f"/api/teachers/{kim}/stop")
    assert phone.get("/api/me").status_code == 401
    desk.post(f"/api/teachers/{kim}/resume")
    assert try_login(phone, "kim") == (200, True)


def test_a_new_device_is_reported_to_the_teacher_and_every_admin(outside: World) -> None:
    kim, boss, second = account(outside, "kim"), account(outside, "boss", "admin"), account(outside, "second", "admin")
    desks = [come_in(outside, "boss"), come_in(outside, "second")]
    phone = come_in(outside, "kim", agent=GALAXY)

    def titles(client: TestClient) -> list[str]:
        return [todo["title"] for todo in client.get("/api/todos").json() if "휴대폰" in todo["title"]]

    news = "kim 선생님 선생님이 새 기기에서 로그인했습니다: 안드로이드 휴대폰 삼성 인터넷"
    assert titles(phone) == ["새 기기에서 로그인했습니다: 안드로이드 휴대폰 삼성 인터넷"]
    assert titles(desks[0]) == titles(desks[1]) == [news]
    # 훔친 비밀번호로 들어온 사람이 자기 기기를 지우거나 한 관리자가 확인해도 다른 관리자의 목록에는 남는다.
    [todo] = [todo for todo in desks[0].get("/api/todos").json() if todo["title"] == news]
    assert desks[0].post(f"/api/todos/{todo['id']}/done").status_code == 200
    [own] = phone.get("/api/me/devices").json()["devices"]
    phone.delete(f"/api/me/devices/{own['id']}")
    assert (titles(desks[0]), titles(desks[1])) == ([], [news])


@pytest.mark.parametrize(
    ("agent", "name"),
    [
        (IPHONE, "아이폰 사파리"),
        (GALAXY, "안드로이드 휴대폰 삼성 인터넷"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 KAKAOTALK 25.1.0", "아이폰 카카오톡"),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15", "맥 또는 아이패드 사파리"),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36", "맥 크롬"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 Edg/140.0.0.0", "윈도우 컴퓨터 엣지"),
        ("<script>alert(1)</script>", "알 수 없는 기기"),
        ("", "알 수 없는 기기"),
    ],
)
def test_devices_are_named_in_plain_words(agent: str, name: str) -> None:
    assert logins.name_of(agent) == name


# 횟수 제한


def test_a_remembered_device_gets_in_while_others_lock_the_id(outside: World) -> None:
    kim = account(outside, "kim")
    phone = come_in(outside, "kim")
    attacker = device(outside, "198.51.100.7")
    assert [try_login(attacker, "kim", WRONG)[0] for _ in range(MAX_FAILURES + 1)] == [401] * (MAX_FAILURES + 1)
    assert "잠겼습니다" in attacker.post("/api/login", json={"login_id": "kim", "password": PASSWORD}).json()["detail"]
    phone.post("/api/logout")
    assert try_login(phone, "kim") == (200, False)
    # 기억한 기기도 따로 세어 다섯 번에서 잠긴다.
    for _ in range(MAX_FAILURES):
        try_login(phone, "kim", WRONG)
    assert try_login(phone, "kim")[0] == 401


def test_admin_confirmation_does_not_share_the_login_lock(outside: World) -> None:
    boss = account(outside, "boss", "admin")
    desk = come_in(outside, "boss")
    attacker = device(outside, "198.51.100.7")
    for _ in range(MAX_FAILURES):
        try_login(attacker, "boss", WRONG)
    assert desk.put("/api/me/password", json={"current": PASSWORD, "password": OWN}).status_code == 200


def test_trying_many_ids_from_one_address_is_stopped(outside: World) -> None:
    account(outside, "kim")
    kakao, home = device(outside, "2001:db8:1:2::5"), device(outside, "198.51.100.8")
    for number in range(MAX_FROM_ADDRESS):
        assert try_login(kakao, f"guess{number}", WRONG) == (401, False)
    # IPv6은 한 집이 쓰는 묶음으로 센다.
    assert try_login(device(outside, "2001:db8:1:2::99"), "kim")[0] == 401
    assert try_login(home, "kim") == (200, True)
    assert not any("2001:db8" in str(row) for row in sql(outside, "select distinct login_id from login_failures"))
    sql(outside, "update login_failures set failed_at = failed_at - interval '11 minutes'")
    assert try_login(kakao, "kim") == (200, True)


def test_the_whole_server_has_a_limit_too(outside: World, monkeypatch: pytest.MonkeyPatch) -> None:
    kim = account(outside, "kim")
    phone = come_in(outside, "kim")
    monkeypatch.setattr("app.auth.MAX_OVERALL", 6)
    for number in range(6):
        try_login(device(outside, f"198.51.100.{number}"), f"guess{number}", WRONG)
    assert try_login(device(outside, "198.51.100.99"), "kim")[0] == 401
    phone.post("/api/logout")
    assert try_login(phone, "kim") == (200, False)


@pytest.mark.parametrize("name", [":device-code", ":studio-code", ":all", ":confirm:1"])
def test_an_odd_id_does_not_lock_something_else(outside: World, name: str) -> None:
    for _ in range(MAX_FAILURES):
        try_login(device(outside), name, WRONG)
    counts = {row["login_id"]: row["n"] for row in sql(outside, "select login_id, count(*)::int as n from login_failures group by login_id")}
    assert counts[f"id{name}"] == MAX_FAILURES and (name == ":all" or name not in counts)


def test_registration_codes_are_counted_by_address(outside: World) -> None:
    boss = account(outside, "boss", "admin")
    desk = come_in(outside, "boss")
    attacker = device(outside, "198.51.100.7")
    for _ in range(MAX_FAILURES + 1):
        assert attacker.post("/api/devices/register", json={"code": "00000000"}).status_code == 401
    code = desk.post("/api/devices", json={"name": "1층 입구"}).json()["code"]
    assert "잠겼습니다" in attacker.post("/api/devices/register", json={"code": code}).json()["detail"]
    assert device(outside, "198.51.100.8").post("/api/devices/register", json={"code": code}).status_code == 200


# 사용하지 않은 로그인


def test_a_login_ends_after_two_weeks_without_use(outside: World) -> None:
    kim = account(outside, "kim")
    phone = come_in(outside, "kim")
    phone.get("/api/me")
    sql(outside, "update sessions set seen_at = now() - interval '13 days'")
    assert phone.get("/api/me").status_code == 200
    assert sql(outside, "select seen_at > now() - interval '1 minute' as fresh from sessions") == [{"fresh": True}]
    sql(outside, "update sessions set seen_at = now() - interval '15 days'")
    assert phone.get("/api/me").status_code == 401
    assert try_login(phone, "kim") == (200, False)


# 비밀번호


def test_a_password_from_an_admin_is_changed_first(outside: World) -> None:
    boss = account(outside, "boss", "admin")
    desk = come_in(outside, "boss")
    body = {"login_id": "kim", "name": "가상 선생님", "password": PASSWORD, "my_password": PASSWORD}
    assert desk.post("/api/teachers", json={**body, "password": "password1234"}).status_code == 422
    kim = desk.post("/api/teachers", json=body).json()["id"]
    phone = come_in(outside, "kim")
    assert phone.get("/api/me").json()["password_temporary"] is True
    refused = phone.get("/api/students")
    assert (refused.status_code, refused.json()["detail"]) == (403, "새 비밀번호를 먼저 정해 주세요.")
    assert phone.put("/api/me/password", json={"password": PASSWORD}).status_code == 409
    assert "아이디" in phone.put("/api/me/password", json={"password": "kim-virtual-door"}).json()["detail"]
    assert phone.put("/api/me/password", json={"password": OWN}).status_code == 200
    assert phone.get("/api/students").status_code == 200 and not phone.get("/api/me").json()["password_temporary"]

    # 관리자도 자기 비밀번호는 지금 비밀번호를 확인하고 바꾼다.
    assert desk.post(f"/api/teachers/{boss}/password", json={"password": OWN, "my_password": PASSWORD}).status_code == 409
    assert desk.put("/api/me/password", json={"password": OWN}).status_code == 403
    # 새 비밀번호를 정해 주면 번호를 기다리던 기기도 처음부터 다시 한다.
    try_login(waiting := device(outside), "kim", OWN)
    assert desk.post(f"/api/teachers/{kim}/password", json={"password": PASSWORD, "my_password": PASSWORD}).status_code == 200
    assert waiting.post("/api/login/code", json={"code": shared_code(outside)}).status_code == 401
    assert phone.get("/api/me").status_code == 401


def test_old_weak_passwords_are_advised_not_blocked(outside: World) -> None:
    kim = account(outside, "kim", password="password1234")
    phone = device(outside)
    assert try_login(phone, "kim", "password1234") == (200, True)
    phone.post("/api/login/code", json={"code": shared_code(outside)})

    def advised() -> bool:
        return "더 안전한 비밀번호로 바꿔 주세요" in phone.get("/api/todos").text

    assert advised() and phone.get("/api/students").status_code == 200
    assert phone.put("/api/me/password", json={"current": "password1234", "password": OWN}).status_code == 200
    assert not advised()
    # 가상 자료만 있는 데모의 계정에는 권하지 않는다.
    outside.settings = replace(outside.settings, photo_source="demo")
    lee = account(outside, "lee", password="demo-password")
    demo = device(outside)
    try_login(demo, "lee", "demo-password")
    demo.post("/api/login/code", json={"code": shared_code(outside)})
    assert "비밀번호" not in demo.get("/api/todos").text


@pytest.mark.parametrize("password", ["short", "1234567890", "aaaaaaaaaaaa", "password1234", "qwer1234!@", "church2026!!", "9876543210ab", "tkfkdgody1234", "kim-and-something", "예수님사랑해1234"])
def test_easy_passwords_are_refused(password: str) -> None:
    assert passwords.problem(password, "kim")


@pytest.mark.parametrize("password", [PASSWORD, OWN, "바다 우산 기차 셋", "Tr0ub4dor&3xy", "plum-river-chair"])
def test_ordinary_long_passwords_are_accepted(password: str) -> None:
    assert passwords.problem(password, "kim") is None


@pytest.fixture
def kakao_page(outside: World) -> Callable[[TestClient], str]:
    def arrive(client: TestClient) -> str:
        client.get("/api/kakao/start", follow_redirects=False)
        state = client.cookies["jw_kakao"]
        return str(client.get("/api/kakao/callback", params={"state": state, "code": "x"}, follow_redirects=False).headers["location"])

    return arrive


def test_kakao_goes_through_the_same_check(outside: World, kakao_page: Callable[[TestClient], str], monkeypatch: pytest.MonkeyPatch) -> None:
    class Known:
        def login_url(self, state: str) -> str:
            return f"https://kauth.test/{state}"

        def who(self, code: str) -> int:
            return 77

    kim = account(outside, "kim")
    sql(outside, "update teachers set kakao_id = 77")
    phone = device(outside, kakao=Known())  # type: ignore[arg-type]
    assert kakao_page(phone) == "/#/login/code"
    assert phone.get("/api/me").status_code == 401
    assert phone.post("/api/login/code", json={"code": shared_code(outside)}).status_code == 200
    phone.post("/api/logout")
    assert kakao_page(phone) == "/#/"
    assert phone.get("/api/me").status_code == 200
