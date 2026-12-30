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
from outside_help import IPHONE, account, code_for, come_in, device, open_to_the_world, try_login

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


def test_a_new_device_cannot_tell_whether_the_password_is_right(outside: World) -> None:
    kim = account(outside, "kim")

    def attempt(login_id: str, password: str, code: str) -> tuple[Any, ...]:
        """다른 기기에서 로그인과 확인 번호 단계까지 간 결과. 무작위 값만 빼고 모두 비교한다."""
        client = device(outside, "198.51.100.7")
        first = client.post("/api/login", json={"login_id": login_id, "password": password})
        cookie = [part for part in first.headers["set-cookie"].split("; ") if not part.startswith("expires")]
        second = client.post("/api/login/code", json={"code": code})
        name, _, value = cookie[0].partition("=")
        return first.status_code, first.json(), name, len(value), cookie[1:], second.status_code, second.json()

    code = code_for(outside, kim)
    wrong = "00000000" if code != "00000000" else "11111111"
    tries = [attempt("kim", PASSWORD, wrong), attempt("kim", WRONG, wrong), attempt("kim", WRONG, code), attempt("nobody", WRONG, code)]
    assert tries == [tries[0]] * 4
    assert tries[0][:2] == (200, {"ok": False, "code_needed": True}) and tries[0][5] == 401
    assert "아이디, 비밀번호, 확인 번호" in tries[0][6]["detail"]

    # 틀린 비밀번호로 입력한 번호는 사용되지 않아 본인이 그대로 쓸 수 있다.
    phone = device(outside)
    assert try_login(phone, "kim") == (200, True)
    assert phone.get("/api/me").status_code == 401 and "jw_session" not in phone.cookies
    assert phone.post("/api/login/code", json={"code": f"{code[:4]} {code[4:]}"}).status_code == 200
    assert phone.get("/api/me").json()["name"] == "kim 선생님"
    # 다음부터는 비밀번호만 입력한다. 다른 기기는 다시 확인한다.
    phone.post("/api/logout")
    assert try_login(phone, "kim") == (200, False)
    assert phone.get("/api/me").status_code == 200
    assert try_login(device(outside), "kim") == (200, True)


def test_right_and_wrong_passwords_are_counted_alike(outside: World) -> None:
    """잠기기까지의 횟수가 다르면 그것으로 비밀번호가 맞았는지 알 수 있다."""
    kim = account(outside, "kim")
    account(outside, "lee")
    for login_id, password in (("kim", PASSWORD), ("lee", WRONG)):
        guesser = device(outside, "198.51.100.7")
        answers = [try_login(guesser, login_id, password) for _ in range(MAX_FAILURES + 1)]
        assert answers == [(200, True)] * MAX_FAILURES + [(401, False)]
    # 확인 번호까지 마친 로그인은 세지 않는다.
    sql(outside, "delete from login_failures")
    for _ in range(MAX_FAILURES + 1):
        come_in(outside, "kim", kim)
    assert sql(outside, "select 1 from login_failures") == []


def test_the_code_step_takes_the_same_work(outside: World, monkeypatch: pytest.MonkeyPatch) -> None:
    kim = account(outside, "kim")
    phones = [device(outside), device(outside), device(outside)]
    for phone, (login_id, password) in zip(phones, (("kim", PASSWORD), ("kim", WRONG), ("nobody", WRONG)), strict=True):
        try_login(phone, login_id, password)
    code_for(outside, kim)
    checked, real = [], auth.password_matches
    monkeypatch.setattr(auth, "password_matches", lambda typed, stored: checked.append(typed) or real(typed, stored))
    for phone in phones:
        phone.post("/api/login/code", json={"code": "12345678"})
    assert len(checked) == 3


def test_a_code_works_once_and_dies_after_five_wrong_tries_or_ten_minutes(outside: World) -> None:
    kim = account(outside, "kim")

    def enter(client: TestClient, code: str) -> int:
        return client.post("/api/login/code", json={"code": code}).status_code

    first, second = device(outside), device(outside)
    try_login(first, "kim"), try_login(second, "kim")
    code = code_for(outside, kim)
    assert enter(first, code) == 200
    assert enter(second, code) == 401

    try_login(second, "kim")
    code = code_for(outside, kim)
    wrong = "00000000" if code != "00000000" else "11111111"
    assert [enter(second, wrong) for _ in range(5)] == [401] * 5
    assert enter(second, code) == 401
    assert enter(second, code_for(outside, kim)) == 200

    try_login(third := device(outside), "kim")
    code = code_for(outside, kim)
    sql(outside, "update login_codes set expires_at = now()")
    assert enter(third, code) == 401
    code = code_for(outside, kim)
    assert code not in str(sql(outside, "select * from login_codes"))
    # 비밀번호를 확인하지 않은 기기는 번호를 알아도 들어오지 못한다.
    assert enter(device(outside), code) == 401
    sql(outside, "update login_waits set expires_at = now()")
    assert enter(third, code) == 401


def test_guessing_a_code_all_at_once_still_gets_five_tries(outside: World) -> None:
    kim = account(outside, "kim")
    phone = device(outside)
    try_login(phone, "kim")
    code_for(outside, kim)
    asked = [threading.Thread(target=lambda: phone.post("/api/login/code", json={"code": "12345678"})) for _ in range(12)]
    for thread in asked:
        thread.start()
    for thread in asked:
        thread.join()
    assert sql(outside, "select failures from login_codes") == [{"failures": logins.MAX_WRONG}]


def test_the_teacher_or_an_admin_makes_the_code(outside: World) -> None:
    kim, boss = account(outside, "kim"), account(outside, "boss", "admin")
    phone, desk = come_in(outside, "kim", kim), come_in(outside, "boss", boss)
    assert phone.get("/api/me/devices").json()["asks"] is True
    for client, path in ((phone, "/api/me/devices/code"), (desk, f"/api/teachers/{kim}/code")):
        made = client.post(path, json={"my_password": PASSWORD})
        assert (made.status_code, made.json()["minutes"]) == (200, 10)
        laptop = device(outside)
        try_login(laptop, "kim")
        assert laptop.post("/api/login/code", json={"code": made.json()["code"]}).status_code == 200
    assert phone.post(f"/api/teachers/{boss}/code", json={"my_password": PASSWORD}).status_code == 403
    assert desk.post("/api/teachers/999/code", json={"my_password": PASSWORD}).status_code == 404
    # 한 선생님의 번호로 다른 선생님의 로그인을 마칠 수 없다.
    other = device(outside)
    try_login(other, "boss")
    assert other.post("/api/login/code", json={"code": code_for(outside, kim)}).status_code == 401


def test_the_mac_makes_the_first_code(outside: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    boss = account(outside, "boss", "admin")
    with outside.pool.connection() as conn:
        shown = create_admin.make_code(conn, None)
        with pytest.raises(SystemExit):
            create_admin.make_code(conn, "nobody")
    code = shown.splitlines()[0].split(": ")[1]
    phone = device(outside)
    try_login(phone, "boss")
    assert phone.post("/api/login/code", json={"code": code}).status_code == 200
    assert phone.get("/api/me").json()["id"] == boss
    account(outside, "second", "admin")
    with outside.pool.connection() as conn, pytest.raises(SystemExit, match="아이디"):
        create_admin.make_code(conn, None)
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
    shared = come_in(outside, "kim", kim)
    planted = shared.cookies["jw_device"]
    try_login(shared, "lee")
    shared.post("/api/login/code", json={"code": code_for(outside, lee)})
    # 새 값으로 바뀌므로 다른 사람이 미리 심어 둔 값은 쓸모가 없어진다.
    assert shared.cookies["jw_device"] != planted
    assert try_login(shared, "kim") == try_login(shared, "lee") == (200, False)
    thief = device(outside)
    thief.cookies.set("jw_device", planted, domain="app.church.test")
    assert try_login(thief, "kim") == try_login(thief, "lee") == (200, True)


def test_a_login_from_before_this_feature_keeps_working(outside: World) -> None:
    kim = account(outside, "kim")
    phone = come_in(outside, "kim", kim)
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
    done = phone.post("/api/login/code", json={"code": code_for(outside, kim)}).headers.get_list("set-cookie")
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
    phone, laptop, other = come_in(outside, "kim", kim), come_in(outside, "kim", kim, agent=GALAXY), come_in(outside, "lee", lee)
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
    phone, laptop, desk = come_in(outside, "kim", kim), come_in(outside, "kim", kim), come_in(outside, "boss", boss)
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
    phone = come_in(outside, "kim", kim)
    desk.post(f"/api/teachers/{kim}/stop")
    assert phone.get("/api/me").status_code == 401
    desk.post(f"/api/teachers/{kim}/resume")
    assert try_login(phone, "kim") == (200, True)


def test_a_new_device_is_reported_to_the_teacher_and_every_admin(outside: World) -> None:
    kim, boss, second = account(outside, "kim"), account(outside, "boss", "admin"), account(outside, "second", "admin")
    desks = [come_in(outside, "boss", boss), come_in(outside, "second", second)]
    phone = come_in(outside, "kim", kim, agent=GALAXY)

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
    phone = come_in(outside, "kim", kim)
    attacker = device(outside, "198.51.100.7")
    assert [try_login(attacker, "kim", WRONG)[0] for _ in range(MAX_FAILURES + 1)] == [200] * MAX_FAILURES + [401]
    assert "잠겼습니다" in attacker.post("/api/login", json={"login_id": "kim", "password": PASSWORD}).json()["detail"]
    phone.post("/api/logout")
    assert try_login(phone, "kim") == (200, False)
    # 기억한 기기도 따로 세어 다섯 번에서 잠긴다.
    for _ in range(MAX_FAILURES):
        try_login(phone, "kim", WRONG)
    assert try_login(phone, "kim")[0] == 401


def test_admin_confirmation_does_not_share_the_login_lock(outside: World) -> None:
    boss = account(outside, "boss", "admin")
    desk = come_in(outside, "boss", boss)
    attacker = device(outside, "198.51.100.7")
    for _ in range(MAX_FAILURES):
        try_login(attacker, "boss", WRONG)
    assert desk.put("/api/me/password", json={"current": PASSWORD, "password": OWN}).status_code == 200


def test_trying_many_ids_from_one_address_is_stopped(outside: World) -> None:
    account(outside, "kim")
    kakao, home = device(outside, "2001:db8:1:2::5"), device(outside, "198.51.100.8")
    for number in range(MAX_FROM_ADDRESS):
        assert try_login(kakao, f"guess{number}", WRONG) == (200, True)
    # IPv6은 한 집이 쓰는 묶음으로 센다.
    assert try_login(device(outside, "2001:db8:1:2::99"), "kim")[0] == 401
    assert try_login(home, "kim") == (200, True)
    assert not any("2001:db8" in str(row) for row in sql(outside, "select distinct login_id from login_failures"))
    sql(outside, "update login_failures set failed_at = failed_at - interval '11 minutes'")
    assert try_login(kakao, "kim") == (200, True)


def test_the_whole_server_has_a_limit_too(outside: World, monkeypatch: pytest.MonkeyPatch) -> None:
    kim = account(outside, "kim")
    phone = come_in(outside, "kim", kim)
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
    desk = come_in(outside, "boss", boss)
    attacker = device(outside, "198.51.100.7")
    for _ in range(MAX_FAILURES + 1):
        assert attacker.post("/api/devices/register", json={"code": "00000000"}).status_code == 401
    code = desk.post("/api/devices", json={"name": "1층 입구"}).json()["code"]
    assert "잠겼습니다" in attacker.post("/api/devices/register", json={"code": code}).json()["detail"]
    assert device(outside, "198.51.100.8").post("/api/devices/register", json={"code": code}).status_code == 200


# 사용하지 않은 로그인


def test_a_login_ends_after_two_weeks_without_use(outside: World) -> None:
    kim = account(outside, "kim")
    phone = come_in(outside, "kim", kim)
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
    desk = come_in(outside, "boss", boss)
    body = {"login_id": "kim", "name": "가상 선생님", "password": PASSWORD, "my_password": PASSWORD}
    assert desk.post("/api/teachers", json={**body, "password": "password1234"}).status_code == 422
    kim = desk.post("/api/teachers", json=body).json()["id"]
    phone = come_in(outside, "kim", kim)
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
    assert waiting.post("/api/login/code", json={"code": code_for(outside, kim)}).status_code == 401
    assert phone.get("/api/me").status_code == 401


def test_old_weak_passwords_are_advised_not_blocked(outside: World) -> None:
    kim = account(outside, "kim", password="password1234")
    phone = device(outside)
    assert try_login(phone, "kim", "password1234") == (200, True)
    phone.post("/api/login/code", json={"code": code_for(outside, kim)})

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
    demo.post("/api/login/code", json={"code": code_for(outside, lee)})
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
    assert phone.post("/api/login/code", json={"code": code_for(outside, kim)}).status_code == 200
    phone.post("/api/logout")
    assert kakao_page(phone) == "/#/"
    assert phone.get("/api/me").status_code == 200
