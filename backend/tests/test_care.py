"""결석 돌봄과 주간 요약: 미입력과 예배 없는 주일은 결석으로 세지 않고, 요약에는 이름이 나오지 않는다."""

from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import api_care, care
from app.preferences import current
from conftest import PASSWORD, World

TUESDAY = date(2026, 12, 22)
SUNDAYS = [date(2026, 12, 20) - timedelta(weeks=n) for n in range(4)]


def ok(response: Any) -> Any:
    assert response.is_success, response.text
    return response.json()


class Room:
    """1반의 담임과 2반의 담임. 아이는 오래전에 등록한 것으로 둔다."""

    def __init__(self, world: World) -> None:
        self.world, self.admin = world, world.client()
        ok(self.admin.put("/api/settings/modules", json={"on": ["care", "weekly"]}))
        self.teacher, self.other = world.client("one", "teacher"), world.client("two", "teacher")
        self.classes = [self._room("1반", self.teacher), self._room("2반", self.other)]

    def _room(self, name: str, teacher: TestClient) -> int:
        room = ok(self.admin.post("/api/classes", json={"name": name}))["id"]
        ok(self.admin.put(f"/api/classes/{room}", json={"name": name, "teacher_ids": [teacher.get("/api/me").json()["id"]]}))
        return int(room)

    def child(self, name: str, states: str = "", room: int = 0, joined: str = "2026-01-04", birthday: str | None = None) -> int:
        """states는 최근 주일부터. o 출석, x 결석, ? 미입력."""
        child = ok(self.admin.post("/api/students", json={"name": name, "grade": 3, "consent_signed_on": "2026-01-01"}))["id"]
        ok(self.admin.put(f"/api/students/{child}/class", json={"class_id": self.classes[room]}))
        for day, state in zip(SUNDAYS, states):
            if state != "?":
                body = {"held_on": str(day), "state": "on_time" if state == "o" else "absent"}
                ok(self.admin.put(f"/api/attendance/{child}", json=body))
        with self.world.pool.connection() as conn:
            conn.execute("update students set created_at = %s where id = %s", (joined, child))
        if birthday:
            ok(self.admin.put(f"/api/children/{child}/fields/basic/birthday", json={"before": None, "after": birthday}))
        return int(child)

    def remind(self, day: date = TUESDAY) -> None:
        with self.world.pool.connection() as conn:
            care.remind(conn, current(conn, self.world.settings.church), day)

    def todos(self, client: TestClient) -> list[str]:
        return [todo["title"] for todo in client.get("/api/todos").json()]


@pytest.fixture
def room(world: World, monkeypatch: pytest.MonkeyPatch) -> Room:
    monkeypatch.setattr(api_care, "today", lambda: TUESDAY)
    return Room(world)


def names(client: TestClient, kind: str) -> list[str]:
    return [child["name"] for child in ok(client.get("/api/care"))[kind]]


def test_only_marked_absences_on_real_sundays_count(room: Room) -> None:
    room.child("가상 개근", "o?oo")  # 12월 13일에는 아무도 출석하지 않아 예배가 없던 날이다.
    room.child("가상 연속", "x?xo")
    room.child("가상 한번", "x?oo")
    room.child("가상 미입력", "x??o")
    room.child("가상 새로", "x???", joined="2026-12-19")
    found = ok(room.teacher.get("/api/care"))
    assert found["sundays"] == ["2026-12-20", "2026-12-06"] and found["weeks"] == 2
    [absent] = found["absences"]
    assert (absent["name"], absent["weeks"], absent["since"]) == ("가상 연속", 2, "2026-12-06")
    [unclear] = found["unclear"]
    assert (unclear["name"], unclear["missing"]) == ("가상 미입력", ["2026-12-06"])


def test_the_number_of_weeks_is_a_setting(room: Room) -> None:
    room.child("가상 개근", "ooo")
    room.child("가상 둘", "xxo"), room.child("가상 셋", "xxx")
    assert names(room.teacher, "absences") == ["가상 둘", "가상 셋"]
    ok(room.admin.put("/api/settings/absence", json={"weeks": 3}))
    assert names(room.teacher, "absences") == ["가상 셋"]


def test_a_sunday_still_being_entered_is_not_judged(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_care, "today", lambda: SUNDAYS[0])
    room.child("가상 개근", "ooo")
    room.child("가상 연속", "?xx")
    room.child("가상 도착", "oxx")
    assert names(room.teacher, "absences") == ["가상 연속"] and names(room.teacher, "unclear") == []


@pytest.mark.parametrize(
    ("born", "day", "found"),
    [
        ("2018-12-21", TUESDAY, date(2026, 12, 21)), ("2018-12-27", TUESDAY, date(2026, 12, 27)), ("2018-12-28", TUESDAY, None),
        ("2018-01-02", date(2026, 12, 30), date(2027, 1, 2)), ("2020-02-29", date(2027, 2, 24), date(2027, 2, 28)),
        ("2020-02-29", date(2028, 2, 29), date(2028, 2, 29)),
    ],
)
def test_birthdays_of_the_week(born: str, day: date, found: date | None) -> None:
    assert care._this_week(date.fromisoformat(born), day - timedelta(days=day.weekday())) == found


def test_todos_reach_the_homeroom_without_names(room: Room) -> None:
    room.child("가상 개근", "oo", birthday="2018-12-24")
    child = room.child("가상 연속", "xx")
    room.child("가상 미입력", "??")
    room.child("가상 이반", "xx", room=1)
    room.remind(), room.remind()
    shown = room.todos(room.teacher)
    assert sorted(shown) == [
        "12월 24일이 생일인 아이에게 축하 인사를 전해 주세요 (1반)", "2주 이상 연속으로 결석한 아이에게 안부를 전해 주세요 (1반)", "출석을 입력하지 않아 결석인지 알 수 없는 아이가 1명 있습니다. 출석을 입력해 주세요 (1반)",
    ]
    assert room.todos(room.other) == ["2주 이상 연속으로 결석한 아이에게 안부를 전해 주세요 (2반)"] and room.todos(room.admin) == []
    with room.world.pool.connection() as conn:
        assert "가상" not in str(conn.execute("select * from todos").fetchall())

    # 출석하면 사라진다. 모듈을 끄면 모두 숨긴다.
    ok(room.admin.put(f"/api/attendance/{child}", json={"held_on": str(SUNDAYS[0]), "state": "late"}))
    room.remind()
    assert len(room.todos(room.teacher)) == 2
    ok(room.admin.put("/api/settings/modules", json={"on": []}))
    assert room.todos(room.teacher) == [] and room.teacher.get("/api/care").status_code == 403


def test_a_contact_goes_to_the_child_document_and_nothing_is_sent(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    room.child("가상 개근", "oo")
    child = room.child("가상 연속", "xx")
    ok(room.teacher.put(f"/api/children/{child}/fields/basic/phone", json={"before": None, "after": "01000001001"}))
    room.remind()
    [absent] = ok(room.teacher.get("/api/care"))["absences"]
    assert absent["phone"] == "010-0000-1001" and len(absent["messages"]) == 3 and all("가상 연속" in text for text in absent["messages"])
    assert absent["waiting"] and absent["contacted_on"] is None
    ok(room.teacher.post(f"/api/care/{child}/contacts", json={"kind": "absence", "note": "감기로 쉬는 중"}))
    [absent] = ok(room.teacher.get("/api/care"))["absences"]
    assert (absent["waiting"], absent["contacted_on"]) == (False, str(TUESDAY)) and room.todos(room.teacher) == []
    [record] = ok(room.teacher.get(f"/api/children/{child}"))["document"]["records"]
    assert (record["type"], record["text"], record["date"]) == ("일상", "결석 안부 연락: 감기로 쉬는 중", str(TUESDAY))
    with room.world.pool.connection() as conn:
        assert conn.execute("select count(*) as n from alerts").fetchone() == {"n": 0}
        assert conn.execute("select count(*) as n from letters").fetchone() == {"n": 0}
        # 연락한 뒤에도 두 주를 더 결석하면 다시 알린다.
        for on in (date(2026, 12, 27), date(2027, 1, 3)):
            conn.execute("insert into attendance select id, %s, false from students where name = '가상 개근'", (on,))
            conn.execute("insert into absences values (%s, %s)", (child, on))
    room.remind(date(2026, 12, 29))
    assert room.todos(room.teacher) == []
    room.remind(date(2027, 1, 5))
    assert room.todos(room.teacher) == ["2주 이상 연속으로 결석한 아이에게 안부를 전해 주세요 (1반)"]


def test_a_contact_can_be_undone(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    room.child("가상 개근", "oo")
    child = room.child("가상 연속", "xx")
    room.remind()
    before = ok(room.teacher.get(f"/api/children/{child}"))["document"]
    made = ok(room.teacher.post(f"/api/care/{child}/contacts", json={"kind": "absence", "note": "감기로 쉬는 중"}))
    path = f"/api/care/contacts/{made['id']}"
    assert room.todos(room.teacher) == [] and room.other.delete(path).status_code == room.admin.delete(path).status_code == 404
    ok(room.teacher.delete(path))
    assert room.teacher.delete(path).status_code == 404
    [absent] = ok(room.teacher.get("/api/care"))["absences"]
    assert absent["waiting"] and absent["contacted_on"] is None
    assert ok(room.teacher.get(f"/api/children/{child}"))["document"] == before
    assert room.todos(room.teacher) == ["2주 이상 연속으로 결석한 아이에게 안부를 전해 주세요 (1반)"]
    # 알림이 사라진 뒤에도 '연락을 마친 아이'에서 취소할 번호를, 오늘 연락한 본인에게만 준다.
    made = ok(room.teacher.post(f"/api/care/{child}/contacts", json={"kind": "absence"}))
    assert [ok(client.get("/api/care"))["absences"][0]["undo_id"] for client in (room.teacher, room.admin)] == [made["id"], None]
    # 지난 날의 연락은 되돌리지 않는다.
    monkeypatch.setattr(api_care, "today", lambda: TUESDAY + timedelta(days=1))
    assert ok(room.teacher.get("/api/care"))["absences"][0]["undo_id"] is None
    assert room.teacher.delete(f"/api/care/contacts/{made['id']}").status_code == 404


def test_my_class_comes_first_and_every_teacher_may_call(room: Room, world: World) -> None:
    room.child("가상 개근", "oo")
    child = room.child("가상 연속", "xx", birthday="2018-12-24")
    other = ok(room.other.get("/api/care"))
    assert "가상 연속" not in str(other) and other["has_class"]
    assert [each["id"] for each in ok(room.other.get("/api/care?everyone=true"))["absences"]] == [child]
    # 맡은 반이 없으면 처음부터 모든 반이 나온다.
    free = world.client("free", "teacher")
    assert names(free, "absences") == names(room.admin, "absences") == ["가상 연속"]
    assert not ok(free.get("/api/care"))["has_class"]
    made = ok(free.post(f"/api/care/{child}/contacts", json={"kind": "absence", "note": "통화함"}))
    [record] = ok(room.teacher.get(f"/api/children/{child}"))["document"]["records"]
    assert record["author_name"] == "free 선생님" and ok(free.delete(f"/api/care/contacts/{made['id']}"))
    assert world.client("tablet", "tablet").get("/api/care").status_code == 403


def test_a_merged_child_keeps_the_contact(room: Room) -> None:
    room.child("가상 개근", "oo")
    keep, gone = room.child("가상 연속", "xx"), room.child("가상 연속", "xx")
    ok(room.teacher.post(f"/api/care/{gone}/contacts", json={"kind": "absence"}))
    ok(room.admin.post("/api/students/merge", json={"keep_id": keep, "remove_id": gone}))
    [absent] = ok(room.teacher.get("/api/care"))["absences"]
    assert absent["id"] == keep and not absent["waiting"]


# 주간 요약


def test_the_weekly_page_has_numbers_and_no_names(room: Room, world: World) -> None:
    room.child("가상 개근", "ooo", birthday="2018-12-20")
    room.child("가상 연속", "xxo"), room.child("가상 미입력", "?oo")
    late = room.child("가상 지각")
    ok(room.admin.put(f"/api/attendance/{late}", json={"held_on": str(SUNDAYS[0]), "state": "late"}))
    ok(room.admin.put(f"/api/attendance/{late}", json={"held_on": str(SUNDAYS[1]), "state": "on_time"}))
    with world.pool.connection() as conn:
        conn.execute("insert into newcomers (student_id, since) values (%s, '2026-12-20')", (late,))
    found = ok(room.admin.get("/api/weekly"))
    assert found["sunday"] == "2026-12-20" and found["attendance"] == {
        "held_on": "2026-12-20", "held": True, "listed": True, "enrolled": 4, "present": 2, "late": 1, "absent": 1, "unknown": 1,
    }
    assert [(week["held"], week["present"]) for week in found["recent"]] == [(False, 0), (True, 3), (True, 3), (True, 2)]
    assert found["newcomers"] == {"joined": 1, "in_course": 1}
    assert found["care"] == {"weeks": 2, "absent": 1, "waiting": 1, "unclear": 0, "birthdays": 1, "contacts": 0}
    printed = room.admin.get("/api/weekly/print?sunday=2026-12-20")
    assert printed.headers["content-type"].startswith("text/html") and "2명 (지각 1명 포함)" in printed.text and "@page" in printed.text
    for text in (str(found), printed.text):
        assert "가상" not in text and "1반" not in text
    assert room.admin.get("/api/weekly?sunday=2026-12-21").status_code == 422
    assert room.admin.get("/api/weekly?sunday=2026-12-27").status_code == 422


def test_a_finished_week_does_not_change_with_later_calls(room: Room, world: World) -> None:
    room.child("가상 개근", "ooo", birthday="2018-12-20")
    child = room.child("가상 연속", "xxo")
    before = ok(room.admin.get("/api/weekly"))["care"]
    assert (before["absent"], before["waiting"]) == (1, 1)
    ok(room.teacher.post(f"/api/care/{child}/contacts", json={"kind": "absence"}))  # 그 주가 끝난 뒤의 화요일
    assert ok(room.admin.get("/api/weekly"))["care"] == before
    with world.pool.connection() as conn:
        conn.execute("update care_contacts set contacted_on = '2026-12-19'")
    after = ok(room.admin.get("/api/weekly"))["care"]
    assert (after["waiting"], after["contacts"]) == (0, 1)


def test_sundays_before_the_first_roster_say_so(room: Room) -> None:
    room.child("가상 하늘", "o", joined="2026-12-14")
    first = room.child("가상 바다", "o", joined="2026-12-10")
    ok(room.admin.put(f"/api/attendance/{first}", json={"held_on": str(SUNDAYS[3]), "state": "on_time"}))
    found = ok(room.admin.get("/api/weekly"))
    assert [(week["listed"], week["held"], week["enrolled"]) for week in found["recent"]] == [
        (False, True, 1), (False, False, 0), (True, False, 1), (True, True, 2),
    ]
    printed = room.admin.get("/api/weekly/print?sunday=2026-12-20").text
    assert printed.count("명단 없음") == 1 and "기록 없음" in printed
    printed = room.admin.get(f"/api/weekly/print?sunday={SUNDAYS[3]}").text
    assert "<th>명단</th><td>명단 없음</td>" in printed and "미입력</th>" not in printed


def test_only_pastors_and_admins_read_the_weekly_page(room: Room, world: World) -> None:
    me = room.other.get("/api/me").json()["id"]
    for role, status in (("homeroom", 403), ("events", 403), ("broadcast", 403), ("pastor", 200)):
        ok(room.admin.put(f"/api/teachers/{me}/powers", json={"my_password": PASSWORD, "admin": False, "roles": [role]}))
        assert room.other.get("/api/weekly").status_code == room.other.get("/api/weekly/print").status_code == status
    assert world.client("tablet", "tablet").get("/api/weekly").status_code == 403
    ok(room.admin.put("/api/settings/modules", json={"on": ["care"]}))
    assert room.admin.get("/api/weekly").status_code == 403
