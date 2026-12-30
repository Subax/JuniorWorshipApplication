"""모든 주소의 권한. 표본을 고르지 않고 앱에 등록된 주소를 전부 확인한다. 새 주소를 만들면 아래 목록에서 자리를 정해야 통과한다."""

import io
import re
from typing import Any, get_args

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from PIL import Image

from app import preferences
from conftest import PASSWORD, World
from test_zones import addresses

Address = tuple[str, str]

OPEN = {
    ("GET", "/api/church"), ("GET", "/api/church/pictures/{picture_id}"),
    ("POST", "/api/login"), ("POST", "/api/login/code"), ("POST", "/api/logout"),
    ("GET", "/api/kakao/start"), ("GET", "/api/kakao/callback"),
    # 관리자가 만든 등록 번호로 연다.
    ("POST", "/api/devices/register"), ("POST", "/api/studio/register"),
    # 외부 서버와 같은 주소. 앨범은 비밀번호, 원고는 링크로 확인한다.
    ("POST", "/api/album/{token}/open"), ("GET", "/api/album"), ("GET", "/api/album/photos/{photo_id}/{size}.jpg"),
    ("POST", "/api/manuscript/{token}"),
    # 권한은 업데이트 도우미가 확인한다(test_updater.py).
    ("GET", "/maintenance/{path:path}"), ("POST", "/maintenance/{path:path}"),
}
"""로그인하지 않아도 답하는 주소의 전부."""

STUDIO = {
    ("PUT", "/api/studio/status"), ("GET", "/api/studio/work"), ("POST", "/api/studio/work/{held_on}/{revision}/found"),
    ("POST", "/api/studio/work/{held_on}/{revision}/playlist"), ("GET", "/api/studio/tools"), ("GET", "/api/studio/songs"),
    ("POST", "/api/studio/drafts"), ("GET", "/api/studio/result"), ("POST", "/api/studio/send"), ("POST", "/api/studio/sound"),
}
"""방송실 맥의 토큰으로만 여는 주소의 전부. 선생님의 로그인으로는 열리지 않는다."""

TABLET = {
    ("GET", "/api/me"), ("POST", "/api/student-screen"), ("POST", "/api/student-screen/leave"), ("GET", "/api/textbook"),
    ("GET", "/api/tablet/students"), ("POST", "/api/tablet/identify"), ("POST", "/api/tablet/enter"), ("POST", "/api/tablet/arrive"),
    ("GET", "/api/tablet/talents/{student_id}"), ("POST", "/api/tablet/talents/{student_id}/claim"),
    ("GET", "/api/tablet/poll"), ("POST", "/api/tablet/poll/{talk_id}"),
    ("GET", "/api/tablet/pin"),
    ("GET", "/api/tablet/events"), ("POST", "/api/tablet/teacher"), ("DELETE", "/api/tablet/teacher"), ("POST", "/api/tablet/teacher/keep"),
    ("GET", "/api/tablet/newcomers"), ("POST", "/api/tablet/newcomers/{student_id}/weeks/{week}"),
    ("GET", "/api/tablet/events/{event_id}/{kind}/{point_id}"), ("PUT", "/api/tablet/events/{event_id}/{kind}/{point_id}/{number}"),
}
"""학생용 태블릿에 열린 주소의 전부. 학생 이름은 학년을 고른 목록에만 나오고, 달란트와 출석은 본인 확인 뒤에 열린다."""

EVERY_TEACHER = {
    # 본인의 것만 바꾼다. 다른 사람의 번호를 넣으면 없는 것으로 답한다.
    "/api/todos/{todo_id}/done", "/api/me/devices/{device_id}", "/api/manittos/{teacher_id}/greeted", "/api/care/contacts/{contact_id}",
    "/api/cover/away/{held_on}", "/api/cover/duties/{held_on}/{kind}/take", "/api/cover/classes/{cover_id}/take", "/api/duties/{held_on}/{kind}/swap",
    "/api/events/{event_id}/me", "/api/events/{event_id}/review", "/api/events/{event_id}/receipts", "/api/events/{event_id}/receipts/{receipt_id}",
    "/api/events/{event_id}/receipts/{receipt_id}/photo.jpg", "/api/wiki/drafts/{draft_id}", "/api/wiki/drafts/{draft_id}/pages/{place}",
    "/api/wiki/drafts/{draft_id}/sentences/{sentence_id}", "/api/wiki/drafts/{draft_id}/sentences", "/api/discussions/{talk_id}/cards/{card_id}",
    # 모든 선생님이 함께 쓰는 일. 진행과 결정은 기능 안에서 진행자인지 확인한다.
    "/api/duties/{held_on}/{kind}/take", "/api/talents/batches/{batch_id}/cancel", "/api/awards/{month}", "/api/newcomers/{student_id}/mate",
    "/api/newcomers/{student_id}/weeks/{week}", "/api/newcomers/{student_id}/weeks/{week}/complete", "/api/events/{event_id}/folder", "/api/events/{event_id}/files", "/api/events/{event_id}/tasks",
    "/api/event-tasks/{task_id}", "/api/events/{event_id}/signup", "/api/wiki/pages/{page_id}", "/api/wiki/pages/{page_id}/revisions",
    "/api/wiki/sources/{source_id}", "/api/wiki/events/{event_id}/tasks", "/api/lesson/sheets/{sheet_id}", "/api/lesson/sheets/{sheet_id}/print",
    "/api/discussions/{talk_id}", *(
        f"/api/discussions/{{talk_id}}/{rest}" for rest in (
            "next", "extend", "cards", "done", "draw", "cards/{card_id}/reply", "bundle", "votes", "ideas/{idea}/place", "votes/close",
            "ideas/{idea}/worries", "decision", "plan", "review", "poll", "poll/close", "ai/bundles", "ai/question", "ai/summary",
        )
    ),
}
"""역할을 묻지 않고 모든 선생님에게 답하면서 주소에 번호가 들어가는 것의 전부. 아이의 정보를 여는 주소는 따로 시험한다(CHILD)."""
CHILD = ("/api/children/", "/api/students/", "/api/photos/", "/api/attendance/", "/api/albums/", "/api/safety/", "/api/care/{student_id}")


@pytest.fixture
def admin(world: World) -> TestClient:
    admin = world.client()
    assert admin.put("/api/settings/modules", json={"on": sorted(get_args(preferences.Module))}).status_code == 200
    return admin


def ask(client: TestClient, address: Address, **more: Any) -> int:
    method, path = address
    path = path.replace("{path:path}", "status").replace("{held_on}", "2026-12-20").replace("{month}", "2026-12").replace("{size}", "view")
    return client.request(method, re.sub(r"\{[^}]*\}", "1", path), **more).status_code


def guards(world: World) -> dict[Address, set[str]]:
    """주소마다 거치는 확인의 이름."""

    def names(dependant: Any) -> set[str]:
        return {getattr(dependant.call, "__name__", ""), *(name for inner in dependant.dependencies for name in names(inner))}

    app = world.visitor().app
    return {
        (method, str(route.path)): names(route.original_route.dependant)
        for route in iter_route_contexts(app.routes) if isinstance(route.original_route, APIRoute)  # type: ignore[attr-defined]
        for method in (route.methods or set()) - {"HEAD"}
    }


def test_nothing_else_answers_without_a_login(world: World, admin: TestClient) -> None:
    every = addresses(admin)
    assert OPEN | STUDIO | TABLET <= every
    visitor = world.visitor()
    answers = {address: ask(visitor, address) for address in every - OPEN}
    assert {address: status for address, status in answers.items() if status != 401} == {}
    # 끊긴 로그인과 아무렇게나 만든 쿠키도 같다.
    visitor.cookies.set("jw_session", "x" * 43)
    assert {ask(visitor, address) for address in every - OPEN} == {401}


def test_a_tablet_opens_only_its_own_addresses(world: World, admin: TestClient) -> None:
    code = admin.post("/api/devices", json={"name": "1층 입구"}).json()["code"]
    tablet, lowered = world.visitor(), world.client("park", "teacher")
    assert tablet.post("/api/devices/register", json={"code": code}).status_code == 200
    lowered.post("/api/student-screen")
    for client in (tablet, lowered):
        answers = {address: ask(client, address) for address in addresses(admin) - OPEN - STUDIO - TABLET}
        assert {address: status for address, status in answers.items() if status != 403} == {}
        assert client.get("/api/me").json()["role"] == "tablet"


def test_the_studio_token_opens_only_studio_addresses(world: World, admin: TestClient) -> None:
    made = admin.post("/api/studio/devices", json={"name": "방송실 맥"}).json()
    token = world.visitor().post("/api/studio/register", json={"code": made["code"]}).json()["token"]
    mac = world.visitor()
    mac.headers["authorization"] = f"Bearer {token}"
    assert ask(mac, ("GET", "/api/studio/work")) == 200
    assert {ask(mac, address) for address in addresses(admin) - OPEN - STUDIO} == {401}
    # 토큰을 쿠키에 넣어도 로그인이 되지 않는다.
    thief = world.visitor()
    thief.cookies.set("jw_session", token)
    assert thief.get("/api/me").status_code == 401
    # 반대로 관리자의 로그인만으로는 도우미의 주소가 열리지 않는다.
    assert {ask(admin, address) for address in STUDIO} == {401}
    admin.delete(f"/api/studio/devices/{made['id']}")
    assert ask(mac, ("GET", "/api/studio/work")) == 401


def test_only_two_kinds_of_keys_are_read_from_a_header(world: World) -> None:
    """방송실 토큰과 입금 알림 열쇠. 입금 알림 열쇠는 알림을 넣는 두 주소에서만 읽는다."""

    def with_header(client: TestClient) -> set[Address]:
        def reads(dependant: Any) -> bool:
            return any(field.name == "authorization" for field in dependant.header_params) or any(map(reads, dependant.dependencies))

        return {
            (method, str(route.path)) for route in iter_route_contexts(client.app.routes)  # type: ignore[attr-defined]
            if isinstance(route.original_route, APIRoute) and reads(route.original_route.dependant) for method in route.methods or set()
        }

    assert with_header(world.visitor()) == STUDIO
    assert with_header(world.guardian()) == {("POST", "/api/bank/alerts"), ("POST", "/api/bank/signal")}


def test_every_numbered_address_has_a_known_owner_rule(world: World) -> None:
    asked = guards(world)
    plain = {
        path for (_, path), names in asked.items()
        if "{" in path and "_teacher" in names and not names & {"_admin", "_editor", "_viewer", "_organizer", "_crew", "_child", "_studio"}
        and not path.startswith(CHILD)
    }
    assert plain == EVERY_TEACHER


def test_a_number_from_another_teacher_opens_nothing(world: World, admin: TestClient) -> None:
    """EVERY_TEACHER의 첫 묶음 중 자료가 남는 것. 다른 선생님의 번호를 넣는다."""
    kim, lee = world.client("kim", "teacher"), world.client("lee", "teacher")
    event = admin.post("/api/events", json={"name": "가상 캠프", "held_on": "2027-01-22"}).json()["id"]
    spent = {"spent_on": "2026-12-20", "amount": "12000", "kind": "간식"}
    made = kim.post(f"/api/events/{event}/receipts", data=spent)
    assert made.status_code == 201, made.text
    receipt = f"/api/events/{event}/receipts/{made.json()['id']}"
    [device] = kim.get("/api/me/devices").json()["devices"]
    for method, path in (("PUT", receipt), ("DELETE", receipt), ("GET", f"{receipt}/photo.jpg"), ("DELETE", f"/api/me/devices/{device['id']}")):
        assert lee.request(method, path, json=spent if method == "PUT" else None).status_code in (403, 404), path
    assert lee.get(f"/api/events/{event}/receipts").json()["receipts"] == []
    assert len(kim.get(f"/api/events/{event}/receipts").json()["receipts"]) == 1
    assert kim.get("/api/me").status_code == 200 and PASSWORD not in kim.get("/api/me").text


def test_a_small_file_that_unfolds_into_a_huge_picture_is_refused(world: World, admin: TestClient) -> None:
    huge = io.BytesIO()
    Image.new("1", (12_000, 12_000)).save(huge, "PNG")
    assert huge.tell() < 100_000
    event = admin.post("/api/events", json={"name": "가상 캠프", "held_on": "2027-01-22"}).json()["id"]
    spent = {"spent_on": "2026-12-20", "amount": "12000", "kind": "간식"}
    refused = admin.post(f"/api/events/{event}/receipts", data=spent, files={"photo": ("a.png", huge.getvalue(), "image/png")})
    assert (refused.status_code, refused.json()["detail"]) == (422, "사진 파일을 열 수 없습니다.")
