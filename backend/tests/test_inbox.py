"""알림 창: 선생님마다 자기 알림만 보고, 읽음은 서버에 남아 어느 기기에서나 같다. 홈의 확인할 일과 같은 자료를 쓴다."""

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from app import alert_kinds, todos
from app.deps import now, today
from app.folders import upcoming_sunday
from conftest import World


def inbox(client: TestClient) -> list[dict[str, Any]]:
    answer = client.get("/api/inbox")
    assert answer.status_code == 200, answer.text
    return list(answer.json())


def titles(client: TestClient, read: bool | None = None) -> list[str]:
    return [item["title"] for item in inbox(client) if read is None or item["read"] is read]


def mark(client: TestClient, keys: list[str], read: bool = True) -> None:
    answer = client.put("/api/inbox", json={"keys": keys, "read": read})
    assert answer.status_code == 200, answer.text


def my_id(client: TestClient) -> int:
    return int(client.get("/api/me").json()["id"])


def test_everything_for_one_teacher_is_gathered(world: World) -> None:
    admin, kim, lee = world.client(), world.client("kim", "teacher"), world.client("lee", "teacher")
    sunday = upcoming_sunday(today())
    with world.pool.connection() as conn:
        conn.execute("delete from duties")
        conn.execute(
            "insert into duties (held_on, kind, teacher_id, swap_wanted) values (%s, 'prayer', %s, false), (%s, 'notice', %s, true), (%s, 'prayer', %s, false)",
            (sunday, my_id(kim), sunday, my_id(lee), sunday + timedelta(weeks=5), my_id(kim)),
        )
        conn.execute("insert into manittos (teacher_id, manito_id) values (%s, %s)", (my_id(lee), my_id(kim)))
        todos.add(conn, "a", "계정", "더 안전한 비밀번호로 바꿔 주세요", "#/settings", my_id(kim))
        todos.add(conn, "b", "연결", "연결 끊김", "#/connections", "admin")
    day = f"{sunday.month}월 {sunday.day}일"
    # 다섯 주 뒤의 순서는 아직 알리지 않는다.
    assert titles(kim) == [
        f"{day} 기도 순서를 맡았습니다", f"{day} 광고 순서를 맡아 줄 선생님을 찾습니다",
        "lee 선생님 선생님께 안부를 전해 주세요", "더 안전한 비밀번호로 바꿔 주세요",
    ]
    assert titles(lee) == [f"{day} 광고 순서를 맡았습니다"]
    assert "연결 끊김" in titles(admin) and "더 안전한 비밀번호로 바꿔 주세요" not in titles(admin)

    # 홈과 같은 자료를 쓰므로, 홈에서 끝낸 일은 알림에서도 사라진다.
    [todo] = kim.get("/api/today").json()["todos"]
    assert kim.post(f"/api/todos/{todo['id']}/done").status_code == 200
    assert kim.post(f"/api/manittos/{my_id(lee)}/greeted").status_code == 200
    left = titles(kim)
    assert f"{day} 기도 순서를 맡았습니다" in left and not any("안부" in title or "비밀번호" in title for title in left)


def test_a_request_is_not_shown_twice_when_the_schedule_module_is_on(world: World) -> None:
    """대타 기능을 켜면 같은 요청이 할 일로 나온다."""
    admin, kim, lee = world.client(), world.client("kim", "teacher"), world.client("lee", "teacher")
    assert admin.put("/api/settings/modules", json={"on": ["roster"]}).status_code == 200
    sunday = upcoming_sunday(today())
    with world.pool.connection() as conn:
        conn.execute("delete from duties")
        conn.execute("insert into duties (held_on, kind, teacher_id) values (%s, 'prayer', %s)", (sunday, my_id(lee)))
        conn.execute("insert into duties (held_on, kind, teacher_id) values (%s, 'notice', %s)", (sunday, my_id(admin)))
    assert lee.post("/api/cover/away", json={"held_on": str(sunday)}).status_code == 201
    day = f"{sunday.month}월 {sunday.day}일"
    assert [title for title in titles(kim) if title.startswith(f"{day} 기도")] == [f"{day} 기도 대타 요청"]


def test_reading_is_remembered_for_each_teacher(world: World) -> None:
    kim, lee = world.client("kim", "teacher"), world.client("lee", "teacher")
    with world.pool.connection() as conn:
        for client in (kim, lee):
            for number in range(2):
                todos.add(conn, f"{my_id(client)}:{number}", "문서", f"할 일 {number}", "#/", my_id(client))
    mine = {item["title"]: item["key"] for item in inbox(kim)}
    theirs = [item["key"] for item in inbox(lee)]
    # 내 목록에 없는 알림과 없는 번호는 저장하지 않는다.
    mark(kim, [mine["할 일 0"], *theirs, "todo:999", "x"])
    assert titles(kim, read=True) == ["할 일 0"] and titles(lee, read=True) == []
    again = world.client("kim", "teacher")
    assert titles(again, read=False) == ["할 일 1"]
    with world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from inbox_reads").fetchone() == {"n": 1}
    mark(kim, list(mine.values()))
    mark(kim, list(mine.values()))
    assert titles(kim, read=False) == []
    # 모두 읽음의 실행 취소
    mark(kim, [mine["할 일 1"]], read=False)
    assert titles(kim, read=False) == ["할 일 1"]


def test_the_window_opens_only_for_teachers(world: World) -> None:
    kim = world.client("kim", "teacher")
    assert kim.post("/api/student-screen").status_code == 200
    assert kim.get("/api/inbox").status_code == 403
    assert kim.put("/api/inbox", json={"keys": []}).status_code == 403
    assert world.visitor().get("/api/inbox").status_code == 401


def test_a_message_from_the_administrator_stays_for_a_month(world: World) -> None:
    admin, kim = world.client(), world.client("kim", "teacher")
    body = {"name": "교사 모임", "body": "#{이름} 선생님, 오후 2시에 모입니다.", "audience": "people", "teacher_ids": [my_id(kim)], "repeats": "now"}
    assert admin.post("/api/alert-kinds", json=body).status_code == 201
    with world.pool.connection() as conn:
        alert_kinds.send_due(conn, now())
    [item] = inbox(kim)
    assert (item["title"], item["text"], item["href"], item["read"]) == ("교사 모임", "kim 선생님 선생님, 오후 2시에 모입니다.", None, False)
    assert inbox(admin) == [item for item in inbox(admin) if item["title"] != "교사 모임"]
    mark(kim, [item["key"]])
    assert titles(kim, read=True) == ["교사 모임"]
    with world.pool.connection() as conn:
        conn.execute("update alert_sends set sent_at = sent_at - interval '31 days'")
    assert inbox(kim) == []


def test_hidden_screens_are_left_out(world: World) -> None:
    """역할에게 숨긴 화면의 요청은 알리지 않는다. 내가 맡은 순서는 알리되, 열리지 않는 화면으로 보내지 않는다."""
    admin, kim, lee = world.client(), world.client("kim", "teacher"), world.client("lee", "teacher")
    sunday = upcoming_sunday(today())
    with world.pool.connection() as conn:
        conn.execute("delete from duties")
        conn.execute(
            "insert into duties (held_on, kind, teacher_id, swap_wanted) values (%s, 'prayer', %s, false), (%s, 'notice', %s, true)",
            (sunday, my_id(kim), sunday, my_id(lee)),
        )
    assert [item["href"] for item in inbox(kim)] == ["#/worship", "#/worship"]
    assert admin.put("/api/settings/screens", json={"hidden": {"none": ["worship"]}}).status_code == 200
    [mine] = inbox(kim)
    assert "맡았습니다" in mine["title"] and mine["href"] is None
