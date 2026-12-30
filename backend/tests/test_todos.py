"""확인할 일: 받을 사람에게만 보이고, 같은 일은 한 번만 생기고, 끝내면 사라진다."""

from app import todos
from conftest import PASSWORD, World


def test_each_person_sees_their_own_list(world: World) -> None:
    admin, pastor, other = world.client(), world.client("pastor", "teacher"), world.client("other", "teacher")
    ids = {name: client.get("/api/me").json()["id"] for name, client in (("pastor", pastor), ("other", other))}
    admin.put(f"/api/teachers/{ids['pastor']}", json={"name": "가상 교역자", "my_password": PASSWORD, "admin": False, "roles": ["pastor"]})
    admin.put("/api/settings/modules", json={"on": ["orders", "wiki"]})
    with world.pool.connection() as conn:
        for _ in range(2):
            todos.add(conn, "wiki:1", "문서", "위키 초안 확인", "#/wiki/1", "pastor")
        todos.add(conn, "orders:1", "신청", "입금 확인", "#/orders", "admin")
        todos.add(conn, "duty:1", "순서", "대타 요청", "#/worship", ids["other"])
    shown = {name: [todo["title"] for todo in client.get("/api/todos").json()] for name, client in (("a", admin), ("p", pastor), ("o", other))}
    assert shown == {"a": ["입금 확인"], "p": ["위키 초안 확인"], "o": ["대타 요청"]}

    [mine] = pastor.get("/api/today").json()["todos"]
    assert mine["href"] == "#/wiki/1"
    assert other.post(f"/api/todos/{mine['id']}/done").status_code == 404
    assert pastor.post(f"/api/todos/{mine['id']}/done").status_code == 200
    with world.pool.connection() as conn:
        todos.add(conn, "wiki:1", "문서", "위키 초안 확인", "#/wiki/1", "pastor")
    assert pastor.get("/api/todos").json() == []

    # 실행 취소는 끝낸 본인만 한다.
    path = f"/api/todos/{mine['id']}/done"
    assert other.delete(path).status_code == admin.delete(path).status_code == 404
    assert pastor.delete(path).status_code == 200 and pastor.delete(path).status_code == 404
    assert [todo["title"] for todo in pastor.get("/api/todos").json()] == ["위키 초안 확인"]


def test_a_condition_that_ends_and_returns_is_shown_again(world: World) -> None:
    admin = world.client()

    def check(broken: bool) -> int:
        with world.pool.connection() as conn:
            todos.keep(conn, broken, "link", "연결", "연결 끊김", "#/connections", "admin")
        return len(admin.get("/api/todos").json())

    assert [check(True), check(True), check(False)] == [1, 1, 0]
    assert check(True) == 1
    admin.post(f"/api/todos/{admin.get('/api/todos').json()[0]['id']}/done")
    assert [check(True), check(False), check(True)] == [0, 0, 1]
