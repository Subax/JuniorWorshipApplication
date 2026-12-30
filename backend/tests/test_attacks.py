"""인터넷에 열기 전 점검에서 찾은 길. 훔친 로그인, 비밀번호 짐작, 다른 사람 잠그기."""

import io
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import api_logins, images
from app.auth import MAX_FAILURES
from conftest import PASSWORD, World
from outside_help import HOST, account, come_in, device, open_to_the_world, try_login

WRONG = "wrong-virtual-password"
PIN = "7391"
UNLOCK, LEAVE = "/api/tablet/teacher", "/api/student-screen/leave"


@pytest.fixture
def outside(world: World) -> World:
    open_to_the_world(world)
    return world


def sql(world: World, query: str) -> list[Any]:
    with world.pool.connection() as conn:
        done = conn.execute(query)  # type: ignore[arg-type]
        return done.fetchall() if done.description else []


def stolen(world: World, victim: TestClient) -> TestClient:
    """다른 곳의 브라우저에 로그인 쿠키만 옮긴 상태. 기기 쿠키는 없다."""
    thief = device(world, "203.0.113.66")
    thief.cookies.set("jw_session", victim.cookies["jw_session"], domain=HOST)
    return thief


@pytest.mark.parametrize("secret", [{"pin": PIN}, {"password": PASSWORD}])
def test_leaving_the_student_screen_keeps_the_same_device(outside: World, secret: dict[str, str]) -> None:
    boss, kim = account(outside, "boss", "admin"), account(outside, "kim")
    assert come_in(outside, "boss", boss).put("/api/tablet-pin", json={"pin": PIN}).status_code == 200
    phone, laptop = come_in(outside, "kim", kim), come_in(outside, "kim", kim)
    thief = stolen(outside, phone)
    thief.post("/api/student-screen")
    assert thief.post(LEAVE, json=secret).status_code == 200
    assert thief.get("/api/me").status_code == 200
    # 새 기기로 기억되지 않는다. 본인이 그 기기를 끊으면 함께 끊긴다.
    assert "jw_device" not in thief.cookies
    listed = laptop.get("/api/me/devices").json()["devices"]
    assert len(listed) == 2
    laptop.delete(f"/api/me/devices/{next(each['id'] for each in listed if not each['here'])}")
    assert thief.get("/api/me").status_code == 401


def test_a_teacher_cannot_guess_the_admin_password_through_the_headcount(outside: World) -> None:
    come_in(outside, "boss", account(outside, "boss", "admin")).put("/api/settings/modules", json={"on": ["events"]})
    lee = come_in(outside, "lee", account(outside, "lee"))
    guess = {"login_id": "boss", "password": WRONG}
    # 선생님 화면에서는 이미 열려 있으므로 받지 않는다.
    assert lee.post(UNLOCK, json={"login_id": "boss", "password": PASSWORD}).status_code == 403
    # 아이들 화면을 새로 열거나 자기 비밀번호를 맞혀도 다시 세지 않는다.
    for _ in range(MAX_FAILURES):
        lee.post("/api/student-screen")
        assert lee.post(UNLOCK, json=guess).status_code == 403
        assert lee.post(UNLOCK, json={"password": PASSWORD}).status_code == 200
        lee.post(LEAVE, json={"password": PASSWORD})
    lee.post("/api/student-screen")
    refused = lee.post(UNLOCK, json={"login_id": "boss", "password": PASSWORD})
    assert refused.status_code == 403 and "잠겼습니다" in refused.json()["detail"]
    assert lee.post(UNLOCK, json={"password": PASSWORD}).status_code == 200


def test_others_cannot_lock_a_teacher_out_of_a_new_device_or_the_student_screen(outside: World) -> None:
    kim = account(outside, "kim")
    tablet = come_in(outside, "kim", kim)
    tablet.post("/api/student-screen")
    attacker = device(outside, "198.51.100.7")
    for _ in range(MAX_FAILURES + 1):
        try_login(attacker, "kim", WRONG)
    assert "잠겼습니다" in attacker.post("/api/login", json={"login_id": "kim", "password": PASSWORD}).json()["detail"]
    assert tablet.post(LEAVE, json={"password": PASSWORD}).status_code == 200
    assert try_login(device(outside, "198.51.100.8"), "kim") == (200, True)


def test_one_id_still_has_a_limit_over_many_addresses(outside: World, monkeypatch: pytest.MonkeyPatch) -> None:
    kim = account(outside, "kim")
    phone = come_in(outside, "kim", kim)
    monkeypatch.setattr("app.auth.MAX_FOR_ID", 8)
    for number in range(8):
        try_login(device(outside, f"198.51.100.{number}"), "kim", WRONG)
    assert try_login(device(outside, "198.51.100.99"), "kim")[0] == 401
    phone.post("/api/logout")
    assert try_login(phone, "kim") == (200, False)


def test_guesses_on_the_student_screen_are_limited(outside: World) -> None:
    tablet = come_in(outside, "kim", account(outside, "kim"))
    tablet.post("/api/student-screen")
    for _ in range(MAX_FAILURES):
        assert tablet.post(LEAVE, json={"password": WRONG}).status_code == 401
    assert "잠겼습니다" in tablet.post(LEAVE, json={"password": PASSWORD}).json()["detail"]


def test_a_stolen_admin_login_cannot_open_other_accounts(outside: World) -> None:
    """관리자의 로그인 쿠키만으로 다른 선생님의 비밀번호나 확인 번호를 얻거나 새 관리자를 만들 수 없다."""
    boss, kim = account(outside, "boss", "admin"), account(outside, "kim")
    desk = come_in(outside, "boss", boss)
    thief = stolen(outside, desk)
    named = {"name": "kim 선생님", "google_email": None, "admin": False, "roles": []}
    made = {"login_id": "thief", "name": "가상", "password": "plum-river-chair", "admin": True}
    asks = [
        ("POST", "/api/teachers", made), ("POST", f"/api/teachers/{kim}/password", {"password": "plum-river-chair"}),
        ("POST", f"/api/teachers/{kim}/code", {}), ("PUT", f"/api/teachers/{kim}/powers", {**named, "admin": True}),
        ("PUT", f"/api/teachers/{kim}/powers", {**named, "roles": ["pastor"]}),
    ]
    before = sql(outside, "select login_id, role, password_hash from teachers order by id")
    for method, path, body in asks:
        assert thief.request(method, path, json={**body, "my_password": ""}).status_code == 403
    # 짐작도 다섯 번에서 멈춘다.
    assert "잠겼습니다" in thief.post(f"/api/teachers/{kim}/code", json={"my_password": PASSWORD}).json()["detail"]
    assert sql(outside, "select login_id, role, password_hash from teachers order by id") == before
    assert sql(outside, "select 1 from login_codes") == [] and sql(outside, "select 1 from teacher_roles") == []
    # 이름처럼 권한과 관계없는 내용은 비밀번호 없이 고친다.
    assert desk.put(f"/api/teachers/{kim}", json={"name": "새 이름", "phone": None, "serves_from": None, "serves_until": None}).status_code == 200
    sql(outside, "delete from login_failures")
    for method, path, body in asks:
        assert desk.request(method, path, json={**body, "my_password": PASSWORD}).status_code in (200, 201)


def test_linking_kakao_needs_the_password(outside: World) -> None:
    class Known:
        def login_url(self, state: str) -> str:
            return f"https://kauth.test/{state}"

        def who(self, code: str) -> int:
            return 77

    kim = account(outside, "kim")
    phone = device(outside, kakao=Known())  # type: ignore[arg-type]
    phone.cookies.set("jw_session", come_in(outside, "kim", kim).cookies["jw_session"], domain=HOST)
    # 훔친 로그인만으로 자기 카카오를 연결하면 비밀번호를 바꿔도 계속 들어올 수 있다.
    assert phone.post("/api/me/kakao").status_code == 422
    assert phone.post("/api/me/kakao", json={"password": WRONG}).status_code == 403
    assert "jw_kakao" not in phone.cookies
    assert phone.post("/api/me/kakao", json={"password": PASSWORD}).status_code == 200


def test_a_flood_of_logins_leaves_the_app_usable(outside: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """비밀번호 확인은 무거우므로 한꺼번에 몇 개만 한다. 기다리는 동안 데이터베이스 연결을 잡지 않는다."""
    monkeypatch.setattr("app.api_logins.WAIT_S", 0.2)
    phone = come_in(outside, "kim", account(outside, "kim"))
    for _ in range(api_logins.AT_ONCE):
        assert api_logins.TURNS.acquire(blocking=False)
    try:
        busy = device(outside).post("/api/login", json={"login_id": "kim", "password": PASSWORD})
        assert busy.status_code == 503 and "잠시 후" in busy.json()["detail"]
        assert phone.get("/api/me").status_code == 200
    finally:
        api_logins.TURNS.release(api_logins.AT_ONCE)
    assert try_login(device(outside), "kim") == (200, True)


def test_big_photos_are_opened_a_few_at_a_time_and_already_small(monkeypatch: pytest.MonkeyPatch) -> None:
    """20MB 안의 사진도 펼치면 한 장에 수백 MB를 쓴다. 여러 기기가 함께 보내도 맥의 메모리를 다 쓰지 않아야 한다."""
    exif = Image.Exif()
    exif[0x0112] = 6  # 옆으로 찍은 사진
    raw = io.BytesIO()
    Image.new("RGB", (4000, 2000), (9, 99, 9)).save(raw, "JPEG", exif=exif)
    open_now, most, turn = 0, 0, images.ImageOps.exif_transpose

    def slow(image: Image.Image) -> Image.Image:
        nonlocal open_now, most
        open_now += 1
        most = max(most, open_now)
        assert max(image.size) <= 2000
        time.sleep(0.05)
        open_now -= 1
        return turn(image)

    monkeypatch.setattr(images.ImageOps, "exif_transpose", slow)
    with ThreadPoolExecutor(8) as people:
        found = list(people.map(lambda _: images.decode(raw.getvalue(), fit=640), range(8)))
    assert {image.size for image in found} == {(320, 640)} and most <= images.AT_ONCE


def test_a_big_file_is_not_received_before_the_login_is_checked(outside: World) -> None:
    """파일을 다 받은 뒤에 거절하면, 로그인하지 않은 사람이 맥의 디스크를 채울 수 있다."""
    taken = 0

    def pieces() -> Iterator[bytes]:
        nonlocal taken
        for _ in range(200):
            taken += 100_000
            yield b"x" * 100_000

    form = {"content-type": "multipart/form-data; boundary=x"}
    stranger = device(outside)
    stranger.cookies.set("jw_session", "made-up", domain=HOST)
    for path in ("/api/settings/pictures", "/api/students/import", "/api/orders/deposits/file"):
        assert stranger.post(path, content=pieces(), headers=form).status_code == 401, path
        assert stranger.post(path, content=b"", headers={**form, "content-length": "20000000"}).status_code == 401, path
    assert stranger.post("/api/studio/work", content=pieces(), headers={**form, "authorization": "Bearer made-up"}).status_code == 401
    assert taken <= 400_000
    kim = come_in(outside, "kim", account(outside, "kim"))
    assert kim.post("/api/settings/pictures", content=pieces(), headers=form).status_code != 401
