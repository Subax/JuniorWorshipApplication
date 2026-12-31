"""교회 밖에서 https로 접속하는 기기. 처음 보는 기기에는 확인 번호를 묻는다."""

from dataclasses import replace

from fastapi.testclient import TestClient

from app import logins
from app.auth import Role, add_teacher
from app.kakao import Kakao
from conftest import PASSWORD, FakeLinks, World

HOST = "app.church.test"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
HOME = "203.0.113.9"


def open_to_the_world(world: World) -> None:
    world.settings = replace(world.settings, secure_cookies=True, app_url=f"https://{HOST}")


def account(world: World, login_id: str, role: Role = "teacher", password: str = PASSWORD) -> int:
    with world.pool.connection() as conn:
        return add_teacher(conn, login_id, f"{login_id} 선생님", password, role, None)


def device(world: World, address: str = HOME, agent: str = IPHONE, kakao: Kakao | None = None) -> TestClient:
    assert world.apps is not None
    app = world.apps.open(world.settings, world.pool, FakeLinks(world.drive, world.events, kakao), world.engine)
    return TestClient(app, base_url=f"https://{HOST}", client=(address, 50000), headers={"user-agent": agent})


def try_login(client: TestClient, login_id: str, password: str = PASSWORD) -> tuple[int, bool]:
    """(응답 번호, 확인 번호가 필요한지)"""
    answer = client.post("/api/login", json={"login_id": login_id, "password": password})
    return answer.status_code, bool(answer.json().get("code_needed"))


def shared_code(world: World) -> str:
    with world.pool.connection() as conn:
        return logins.shared_code(conn)[0]


def come_in(world: World, login_id: str, address: str = HOME, agent: str = IPHONE) -> TestClient:
    """확인 번호까지 마치고 로그인한 기기."""
    client = device(world, address, agent)
    assert try_login(client, login_id) == (200, True)
    assert client.post("/api/login/code", json={"code": shared_code(world)}).status_code == 200
    return client


def newcomer(world: World, login_id: str, role: str = "teacher") -> TestClient:
    """계정을 만들고 들어온 기기."""
    account(world, login_id, role)
    return come_in(world, login_id)
