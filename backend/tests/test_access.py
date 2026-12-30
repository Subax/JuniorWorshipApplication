"""열람 기록: 아이의 정보가 나오는 모든 주소가 답을 보내기 전에 기록을 남기고, 앱은 그 기록을 읽거나 고치지 못한다."""

import re
import sys
from datetime import timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import access_report
from app.deps import today
from conftest import World, enroll, picture
from event_help import Camp, open_camp
from test_zones import addresses

NAME, GONE = "가상 노을", "가상 이별"
MARKS = (NAME, GONE, "010-0000-7001", "가상땅콩", "가상 심방 내용")
MODULES = ["care", "discussion", "drive", "events", "lesson", "orders", "roster", "safety", "captions", "sound", "weekly", "wiki"]


def ok(response: Any) -> Any:
    assert response.is_success, response.text
    return response.json()


def logged(world: World) -> list[dict[str, Any]]:
    with world.pool.connection() as conn:
        return conn.execute("select action, target, children, address, teacher_id from audit.access_log order by id").fetchall()


def forget(world: World) -> None:
    """운영에서는 누구도 지울 수 없으므로 시험에서만 쓰는 방법으로 비운다."""
    with world.pool.connection() as conn:
        conn.execute("set local session_replication_role = replica")
        conn.execute("delete from audit.access_log")


class Church:
    """한 아이의 자료를 정보가 나오는 모든 화면에 채운 교회."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.camp: Camp = open_camp(world)
        self.admin = admin = self.camp.admin
        ok(admin.put("/api/settings/modules", json={"on": MODULES}))
        self.child = enroll(admin, NAME, 3, 0)
        self.gone = ok(admin.post("/api/students", json={"name": GONE, "grade": 6, "consent_signed_on": "2026-12-01"}))["id"]
        for field, value in {
            "basic/phone": MARKS[2], "basic/birthday": f"2016-{today():%m-%d}", "safety/allergies": [MARKS[3]],
        }.items():
            ok(admin.put(f"/api/children/{self.child}/fields/{field}", json={"before": None, "after": value}))
        ok(admin.post(f"/api/children/{self.child}/records", json={"type": "심방", "date": str(today()), "text": MARKS[4]}))
        ok(admin.post(f"/api/students/{self.child}/face", files={"photo": ("face.jpg", picture(0), "image/jpeg")}))
        world.drive.put("261220", "a", picture(0)), world.drive.put("261220", "b", picture(0))
        world.sync()
        ok(admin.post("/api/photos/2/people", json={"student_id": self.child, "present": None}))
        with world.pool.connection() as conn:
            conn.execute("insert into newcomers (student_id, since) values (%s, %s)", (self.child, today()))
        self.sunday = today() - timedelta(days=today().isoweekday() % 7)
        ok(admin.put(f"/api/attendance/{self.child}", json={"held_on": str(self.sunday), "state": "on_time"}))
        ok(admin.post("/api/talents/grants", json={"target": {"kind": "everyone"}, "amount": 5, "reason": "암송"}))
        ok(admin.post("/api/orders/phones", json={"name": "가상 휴대폰"}))
        body = {"name": "가상 QT책", "price": 12_000, "closes_on": str(today()), "note": ""}
        self.offer = ok(admin.post("/api/orders/offers", json=body))["id"]
        token = ok(admin.post(f"/api/orders/offers/{self.offer}/open"))["share"]["url"].rsplit("/", 1)[1]
        ok(admin.post("/api/settings/alerts/order_received/approve", json={"template_id": "KA"}))
        camping = self.camp.apply(NAME, phone=MARKS[2], allergies=[MARKS[3]], medicine="", health_agreed=True)
        self.bus = ok(admin.post(f"{self.camp.path}/buses", json={"name": "1호차"}))[0]["id"]
        self.camp.token = token
        booked = self.camp.order(NAME, phone=MARKS[2])
        self.numbers = (camping["number"], booked["number"])
        admin.get(f"{self.camp.path}/applications"), admin.get("/api/orders/letters")
        for number in self.numbers:
            ok(admin.put(f"/api/orders/applications/{number}/student", json={"student_id": self.child}))
        with world.pool.connection() as conn:
            conn.execute(
                "insert into personal.deposits (paid_at, has_time, amount, payer) values (now(), true, 12000, %s)", (NAME,)
            )
        self.camp.round()

    def leaves(self) -> int:
        """이 아이의 정보를 본 기록의 수."""
        return sum(self.child in row["children"] for row in logged(self.world))


@pytest.fixture
def church(world: World) -> Church:
    return Church(world)


def watched(church: Church) -> dict[str, str]:
    """아이의 정보가 나오는 주소와, 가상 아이의 자료를 여는 실제 주소."""
    child, event = church.child, church.camp.event
    return {
        "/api/gallery": "/api/gallery?by=person",
        "/api/photos": f"/api/photos?by=person&key={child}",
        "/api/photos/{photo_id}": "/api/photos/1",
        "/api/photos/{photo_id}/{size}.jpg": "/api/photos/1/view.jpg",
        "/api/review": "/api/review",
        "/api/students": "/api/students",
        "/api/students/promotion": "/api/students/promotion",
        "/api/students/merge": f"/api/students/merge?keep_id={child}&remove_id={church.gone}",
        "/api/students/{student_id}/album": f"/api/students/{child}/album",
        "/api/students/{student_id}/album/{photo_id}.jpg": f"/api/students/{child}/album/1.jpg",
        "/api/tablet/students": "/api/tablet/students?grade=3",
        "/api/tablet/talents/{student_id}": f"/api/tablet/talents/{child}",
        "/api/attendance": f"/api/attendance?held_on={today()}",
        "/api/talents": "/api/talents",
        "/api/newcomers": "/api/newcomers",
        "/api/tablet/newcomers": "/api/tablet/newcomers",
        "/api/awards/{month}": f"/api/awards/{church.sunday:%Y-%m}",
        "/api/children/{student_id}": f"/api/children/{child}",
        "/api/children/{student_id}/history": f"/api/children/{child}/history",
        "/api/children/{student_id}/history/{revision}": f"/api/children/{child}/history/1",
        "/api/safety/cards": "/api/safety/cards",
        "/api/safety/cards/{student_id}": f"/api/safety/cards/{child}",
        "/api/safety/cards/{student_id}/incidents": f"/api/safety/cards/{child}/incidents",
        "/api/care": "/api/care",
        "/api/orders/offers/{offer_id}": f"/api/orders/offers/{church.offer}",
        "/api/orders/offers/{offer_id}/handout": f"/api/orders/offers/{church.offer}/handout",
        "/api/orders/offers/{offer_id}/handout.xlsx": f"/api/orders/offers/{church.offer}/handout.xlsx",
        "/api/orders/deposits": "/api/orders/deposits",
        "/api/orders/letters": "/api/orders/letters",
        "/api/events/{event_id}/applications": f"/api/events/{event}/applications",
        "/api/events/{event_id}/rooms/{kind}": f"/api/events/{event}/rooms/room",
        "/api/tablet/events/{event_id}/{kind}/{point_id}": f"/api/tablet/events/{event}/bus/{church.bus}",
    }


NOT_ABOUT_CHILDREN = {
    "/api/tablet/pin", "/api/tablet-pin", "/api/me", "/api/me/screen", "/api/me/alerts", "/api/me/kakao", "/api/me/devices", "/api/devices", "/api/upload", "/api/today", "/api/duties", "/api/textbook",
    "/api/teachers", "/api/todos", "/api/inbox", "/api/alert-kinds", "/api/students/form.xlsx", "/api/child-fields", "/api/classes", "/api/settings", "/api/settings/changes",
    "/api/settings/pictures/{picture_id}/veil", "/api/settings/export", "/api/connections", "/maintenance/{path:path}", "/api/church",
    "/api/church/pictures/{picture_id}", "/api/album", "/api/album/photos/{photo_id}/{size}.jpg", "/api/events",
    "/api/calendar", "/api/calendar/imports", "/api/calendar/imports/{import_id}",
    "/api/events/{event_id}/files", "/api/mottos", "/api/events/{event_id}/signup", "/api/events/{event_id}/meals",
    "/api/events/{event_id}/meals.xlsx", "/api/events/{event_id}/me", "/api/events/{event_id}/points", "/api/events/{event_id}/notices",
    "/api/events/{event_id}/review", "/api/events/{event_id}/receipts", "/api/events/{event_id}/receipts/{receipt_id}/photo.jpg",
    "/api/events/{event_id}/settlement.xlsx", "/api/events/{event_id}/record", "/api/events/{event_id}/steps", "/api/tablet/events", "/api/discussions",
    "/api/discussions/teachers", "/api/discussions/perspectives", "/api/discussions/seeds", "/api/discussions/{talk_id}", "/api/tablet/poll",
    "/api/ai/status", "/api/ai/usage", "/api/wiki", "/api/wiki/search", "/api/wiki/pages/{page_id}", "/api/wiki/pages/{page_id}/revisions",
    "/api/wiki/sources/{source_id}", "/api/wiki/events/{event_id}/materials", "/api/wiki/drafts/{draft_id}", "/api/wiki/similar",
    "/api/wiki/check", "/api/lesson/sheets", "/api/lesson/sermon", "/api/lesson/sheets/{sheet_id}", "/api/lesson/sheets/{sheet_id}/print",
    "/api/orders/offers", "/api/orders/expired", "/api/orders/phones", "/api/orders/phones/status", "/api/sunday", "/api/captions",
    "/api/captions/library", "/api/captions/links", "/api/captions/{held_on}", "/api/captions/{held_on}/export",
    "/api/captions/{held_on}/files/{number}.txt", "/api/studio/devices", "/api/studio/work", "/api/studio/tools", "/api/studio/songs",
    "/api/studio/result", "/api/weekly", "/api/weekly/print", "/api/cover", "/api/sound", "/api/drive/folder", "/api/drive/recent",
    "/api/drive/search", "/api/drive/file", "/api/drive/file/table", "/api/drive/file/view", "/api/drive/file/download", "/api/kakao/start",
    "/api/kakao/callback",
}
"""아이의 이름이나 연락처가 없는 주소. 여기에 더하기 전에 돌려주는 값을 확인한다."""


def test_every_address_with_child_information_leaves_a_record(world: World, church: Church) -> None:
    """새 주소를 만들면 두 목록 중 하나에 넣어야 통과한다."""
    known = watched(church)
    assert {path for method, path in addresses(church.admin) if method == "GET"} == {
        *known, "/api/students/archived", *NOT_ABOUT_CHILDREN,
    }
    for path, url in known.items():
        forget(world)
        answer = church.admin.get(url)
        assert answer.status_code == 200, f"{path} {answer.text}"
        assert church.leaves() > 0, f"{path}에 열람 기록이 없습니다."
    for path in sorted(NOT_ABOUT_CHILDREN):
        url = re.sub(r"\{event_id\}", str(church.camp.event), path)
        answer = church.admin.get(re.sub(r"\{[^}]*\}", "1", url), follow_redirects=False)
        assert not any(mark in answer.text for mark in MARKS), f"{path}의 답에 아이의 정보가 있습니다."
    ok(church.admin.post("/api/students/archive", json={"student_ids": [church.gone]}))
    forget(world)
    assert [row["name"] for row in ok(church.admin.get("/api/students/archived"))] == [GONE]
    assert [row["children"] for row in logged(world)] == [[church.gone]]


def test_answers_to_changes_leave_a_record_too(world: World, church: Church) -> None:
    """바꾼 뒤에 명단을 다시 돌려주는 주소."""
    event, offer = f"/api/events/{church.camp.event}", f"/api/orders/offers/{church.offer}"
    meals = church.camp.meals()
    for method, url, body in (
        ("POST", f"{offer}/close", None),
        ("POST", f"{offer}/open", None),
        ("POST", f"{offer}/students", None),
        ("PUT", f"{event}/applications/{church.numbers[0]}/meals", {"meals": meals[:1]}),
        ("POST", f"{event}/rooms/room/draft", {"size": 6}),
        ("PUT", f"{event}/rooms/room/size", {"size": 5}),
        ("POST", f"{event}/rooms/room", {"name": "가상 방"}),
        ("PUT", f"{event}/rooms/room/people/{church.numbers[0]}", {"room_id": None}),
        ("POST", "/api/photos/1/people", {"student_id": church.child, "present": True}),
        ("POST", f"/api/children/{church.child}/exports", {"format": "json"}),
    ):
        forget(world)
        answer = church.admin.request(method, url, json=body)
        assert answer.is_success and any(mark in answer.text for mark in MARKS), f"{url} {answer.text}"
        assert church.leaves() > 0, f"{method} {url}에 열람 기록이 없습니다."


def test_a_record_says_who_saw_whose_what_from_where(world: World) -> None:
    child = enroll(world.client(), NAME, 3, 0)
    teacher = world.client("park", "teacher")
    here = TestClient(teacher.app, cookies=teacher.cookies, client=("192.168.0.7", 50000))
    forget(world)
    ok(here.get(f"/api/children/{child}"))
    me = ok(here.get("/api/me"))["id"]
    assert logged(world) == [
        {"action": "아이 문서 조회", "target": "", "children": [child], "address": "192.168.0.7", "teacher_id": me}
    ]


def test_pictures_without_names_leave_a_record_of_who_looked(world: World, church: Church) -> None:
    """누구의 사진인지 모르는 목록과 작은 사진은 아이의 번호 없이, 본 사람과 시각만 남긴다."""
    forget(world)
    ok(church.admin.get("/api/photos?by=date&key=2026-12-20"))
    for _ in range(3):
        assert church.admin.get("/api/photos/1/thumb.jpg").status_code == 200
    assert [(row["action"], row["target"], row["children"]) for row in logged(world)] == [
        ("사진 목록 조회", "date:2026-12-20", []), ("작은 사진 조회", "", []),
    ]


def test_the_same_look_within_a_minute_is_one_record(world: World) -> None:
    admin = world.client()
    child, other = enroll(admin, NAME, 3, 0), enroll(admin, "가상 바다", 3, 1)
    forget(world)
    for _ in range(3):
        ok(admin.get(f"/api/children/{child}"))
    assert len(logged(world)) == 1
    ok(admin.get(f"/api/children/{other}")), ok(world.client("second", "admin").get(f"/api/children/{child}"))
    assert len(logged(world)) == 3
    with world.pool.connection() as conn:
        conn.execute("set local session_replication_role = replica")
        conn.execute("update audit.access_log set at = at - interval '1 minute'")
    ok(admin.get(f"/api/children/{child}"))
    assert len(logged(world)) == 4
    # 바꾼 일은 모으지 않는다.
    for before, after in ((None, "그림"), ("그림", "축구"), ("축구", "그림")):
        ok(admin.put(f"/api/children/{child}/fields/basic/likes", json={"before": before, "after": after}))
    assert len(logged(world)) == 7


def test_nothing_is_shown_when_the_record_cannot_be_kept(world: World) -> None:
    admin = world.client()
    child = enroll(admin, NAME, 3, 0)
    quiet = TestClient(admin.app, cookies=admin.cookies, raise_server_exceptions=False)
    with world.pool.connection() as conn:
        conn.execute("alter table audit.access_log rename to kept")
    try:
        for url in (f"/api/children/{child}", "/api/students", "/api/safety/cards", f"/api/attendance?held_on={today()}"):
            answer = quiet.get(url)
            assert answer.status_code in (403, 500) and NAME not in answer.text
    finally:
        with world.pool.connection() as conn:
            conn.execute("alter table audit.kept rename to access_log")
    assert NAME in quiet.get(f"/api/children/{child}").text


def test_the_app_cannot_read_or_change_the_records(world: World) -> None:
    enroll(world.client(), NAME, 3, 0)
    for query in (
        "select * from audit.access_log", "update audit.access_log set action = ''", "delete from audit.access_log",
        "truncate audit.access_log", "insert into audit.access_log (action) values ('가')", "alter table audit.access_log disable trigger all",
    ):
        with world.app_pool.connection() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(query)  # type: ignore[arg-type]
    # 소유자의 연결로 실수해도 막는다.
    for query in ("update audit.access_log set action = ''", "delete from audit.access_log", "truncate audit.access_log"):
        with world.pool.connection() as conn, pytest.raises(psycopg.errors.RaiseException, match="고치거나 지울 수 없습니다"):
            conn.execute(query)  # type: ignore[arg-type]
    assert logged(world)


def test_the_report_is_only_for_the_mac(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    child, other = enroll(admin, NAME, 3, 0), enroll(admin, "가상 바다", 3, 1)
    forget(world)
    ok(teacher.get(f"/api/children/{child}")), ok(teacher.get("/api/students")), ok(admin.get(f"/api/children/{other}"))
    for name, value in (("DATABASE_URL", world.settings.database_url), ("FACE_KEY", world.settings.face_key)):
        monkeypatch.setenv(name, value)

    def report(*args: str) -> list[list[str]]:
        monkeypatch.setattr(sys, "argv", ["access_report", *args])
        access_report.main()
        head, *rows = [line.split("\t") for line in capsys.readouterr().out.splitlines()]
        assert head == ["시각", "선생님", "한 일", "대상", "아이", "접속 주소"]
        return [row[1:3] + row[4:5] for row in rows]

    assert report() == [
        ["park 선생님(park)", "아이 문서 조회", f"{NAME}({child})"],
        ["park 선생님(park)", "학생 명단 조회", f"{NAME}({child}), 가상 바다({other})"],
        ["admin 선생님(admin)", "아이 문서 조회", f"가상 바다({other})"],
    ]
    assert report("--teacher", "park", "--child", str(other)) == [["park 선생님(park)", "학생 명단 조회", f"가상 바다({other}) 외 1명"]]
    assert len(report("--child", NAME, "--from", str(today()), "--to", str(today()))) == 2
    assert report("--to", "2020-01-01") == []
    # 이름에 넣은 줄바꿈과 탭으로 가짜 기록을 만들지 못한다.
    with world.pool.connection() as conn:
        conn.execute("update teachers set name = e'가\\n2026-12-01 03:00:00\\t나' where login_id = 'park'")
    assert [row[0] for row in report("--teacher", "park")] == ["가 2026-12-01 03:00:00 나(park)"] * 2
    with world.pool.connection() as conn:
        conn.execute("update teachers set name = 'park 선생님' where login_id = 'park'")
    ok(admin.post(f"/api/students/{child}/erase", json={"name": NAME, "password": "virtual-password"}))
    assert report("--child", str(child))[0] == ["park 선생님(park)", "아이 문서 조회", f"삭제한 학생({child})"]
    with pytest.raises(SystemExit, match="'가상 없음' 선생님을 찾을 수 없습니다."):
        report("--teacher", "가상 없음")
