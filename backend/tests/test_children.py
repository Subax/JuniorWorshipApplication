"""아이 문서: 모든 아이가 같은 양식을 쓰고, 모든 선생님이 읽고, 담임과 교역자, 관리자가 고친다."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import World


def add_child(admin: TestClient, name: str = "가상 노을") -> int:
    made = admin.post("/api/students", json={"name": name, "grade": 1, "consent_signed_on": "2026-12-01"})
    return int(made.json()["id"])


def write(client: TestClient, child: int, field: str, before: Any, after: Any):  # type: ignore[no-untyped-def]
    return client.put(f"/api/children/{child}/fields/{field}", json={"before": before, "after": after})


def read(client: TestClient, child: int) -> dict[str, Any]:
    found = client.get(f"/api/children/{child}")
    assert found.status_code == 200, found.text
    return dict(found.json())


VISIT = {"type": "심방", "date": "2026-12-20", "text": "2월에 이사 예정", "next": "이사 날짜 확인"}


def test_every_child_starts_with_the_same_empty_form(world: World) -> None:
    admin = world.client()
    page = read(admin, add_child(admin))
    assert page["document"] == {
        "schema": "child/1",
        "basic": {"birthday": None, "guardian": None, "phone": None, "siblings": None, "likes": None},
        "safety": {"allergies": None, "health_note": None, "going_home": None, "emergency_contacts": None, "pickup_people": None},
        "faith": {"first_visit": None, "baptism": None, "memorized": None, "favorite_song": None},
        "records": [],
        "custom": {},
    }
    assert (page["revision"], page["filled"], page["fields"]) == (0, 0, 14)


def test_no_allergy_counts_as_an_answer_but_not_asked_does_not(world: World) -> None:
    admin = world.client()
    child = add_child(admin)
    assert write(admin, child, "safety/allergies", None, []).status_code == 200
    page = read(admin, child)
    assert page["document"]["safety"]["allergies"] == []
    assert page["filled"] == 1
    write(admin, child, "safety/allergies", [], None)
    assert read(admin, child)["filled"] == 0


@pytest.mark.parametrize(
    ("field", "value", "saved"),
    [
        ("basic/phone", "01000001001", "010-0000-1001"),
        ("basic/phone", "010 0000 1001", "010-0000-1001"),
        ("basic/guardian", "  어머니 ", "어머니"),
        ("basic/likes", "   ", None),
        ("basic/birthday", "2019-05-14", "2019-05-14"),
        ("safety/allergies", [" 땅콩 ", "", "땅콩", "우유"], ["땅콩", "우유"]),
    ],
)
def test_values_are_tidied_before_saving(world: World, field: str, value: Any, saved: Any) -> None:
    admin = world.client()
    child = add_child(admin)
    assert write(admin, child, field, None, value).status_code == 200
    section, name = field.split("/")
    assert read(admin, child)["document"][section][name] == saved


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("basic/phone", "1234"),
        ("basic/birthday", "2999-01-01"),
        ("basic/birthday", "봄"),
        ("safety/allergies", "땅콩"),
        ("basic/guardian", "가" * 201),
    ],
)
def test_values_outside_the_form_are_refused(world: World, field: str, value: Any) -> None:
    admin = world.client()
    child = add_child(admin)
    refused = write(admin, child, field, None, value)
    assert refused.status_code == 422
    assert isinstance(refused.json()["detail"], str)
    assert read(admin, child)["revision"] == 0


def test_unknown_fields_do_not_exist(world: World) -> None:
    admin = world.client()
    child = add_child(admin)
    for field in ("basic/score", "records/0", "custom/x", "schema/x"):
        assert write(admin, child, field, None, "값").status_code == 404
    assert admin.get("/api/children/9999").status_code == 404


def test_two_teachers_editing_the_same_field_see_both_values(world: World) -> None:
    admin, other = world.client(), world.client("second", "admin")
    child = add_child(admin)
    assert write(admin, child, "basic/likes", None, "그림").status_code == 200
    clash = write(other, child, "basic/likes", None, "축구")
    assert clash.status_code == 409
    assert clash.json()["current"] == "그림"
    # 서로 다른 칸은 충돌하지 않는다.
    assert write(other, child, "basic/siblings", None, "동생 1명").status_code == 200
    assert read(admin, child)["document"]["basic"]["likes"] == "그림"


def test_records_keep_the_author_and_the_newest_comes_first(world: World) -> None:
    admin = world.client()
    child = add_child(admin)
    assert admin.post(f"/api/children/{child}/records", json={**VISIT, "date": "2026-12-06", "text": "먼저"}).status_code == 201
    assert admin.post(f"/api/children/{child}/records", json=VISIT).status_code == 201
    records = read(admin, child)["document"]["records"]
    assert [r["text"] for r in records] == ["2월에 이사 예정", "먼저"]
    assert records[0]["author_name"] == "admin 선생님"
    assert len({r["id"] for r in records}) == 2
    assert admin.post(f"/api/children/{child}/records", json={**VISIT, "type": "평가"}).status_code == 422
    assert admin.post(f"/api/children/{child}/records", json={**VISIT, "text": " "}).status_code == 422


def test_undo_returns_to_the_previous_revision_and_history_keeps_both(world: World) -> None:
    admin = world.client()
    child = add_child(admin)
    write(admin, child, "basic/likes", None, "그림")
    admin.post(f"/api/children/{child}/records", json=VISIT)
    undone = admin.post(f"/api/children/{child}/restore", json={"revision": 1, "seen": 2})
    assert undone.status_code == 200
    page = read(admin, child)
    assert (page["revision"], page["document"]["records"], page["document"]["basic"]["likes"]) == (3, [], "그림")
    history = admin.get(f"/api/children/{child}/history").json()
    assert [(h["revision"], h["change"], h["teacher"]) for h in history] == [
        (3, "1번 내용으로 복구", "admin 선생님"),
        (2, "심방 기록 추가", "admin 선생님"),
        (1, "좋아하는 것 수정", "admin 선생님"),
    ]
    assert admin.get(f"/api/children/{child}/history/2").json()["records"][0]["text"] == VISIT["text"]
    # 그 사이 다른 사람이 고쳤으면 복구하지 않는다.
    assert admin.post(f"/api/children/{child}/restore", json={"revision": 0, "seen": 2}).status_code == 409
    assert admin.post(f"/api/children/{child}/restore", json={"revision": 0, "seen": 3}).status_code == 200
    assert read(admin, child)["filled"] == 0


def test_every_teacher_reads_and_only_the_homeroom_pastor_and_admin_write(world: World) -> None:
    admin = world.client()
    homeroom, other = world.client("homeroom", "teacher"), world.client("other", "teacher")
    child = add_child(admin)
    admin.post(f"/api/children/{child}/records", json=VISIT)
    room = admin.post("/api/classes", json={"name": "1학년 1반"}).json()["id"]
    me = homeroom.get("/api/me").json()["id"]
    assert admin.put(f"/api/classes/{room}", json={"name": "1학년 1반", "teacher_ids": [me]}).status_code == 200
    assert admin.put(f"/api/students/{child}/class", json={"class_id": room}).status_code == 200

    for teacher, can_edit in ((homeroom, True), (other, False)):
        page = read(teacher, child)
        assert page["document"]["records"][0]["text"] == VISIT["text"] and page["can_edit"] is can_edit
        assert (page["child"]["class_name"], page["child"]["teachers"]) == ("1학년 1반", ["homeroom 선생님"])
        for path in ("/history", "/history/1"):
            assert teacher.get(f"/api/children/{child}{path}").status_code == 200
        [listed] = teacher.get("/api/students").json()
        assert (listed["mine"], listed["class_name"]) == (can_edit, "1학년 1반")

    refused = write(other, child, "basic/likes", None, "그림")
    assert refused.status_code == 403 and "담임과 교역자, 관리자만" in refused.json()["detail"]
    assert other.post(f"/api/children/{child}/records", json=VISIT).status_code == 403
    assert other.post(f"/api/children/{child}/restore", json={"revision": 0, "seen": 1}).status_code == 403
    assert write(homeroom, child, "basic/likes", None, "그림").status_code == 200

    # 담임이 바뀌면 수정은 바로 닫힌다.
    admin.put(f"/api/classes/{room}", json={"name": "1학년 1반", "teacher_ids": []})
    assert read(homeroom, child)["can_edit"] is False
    assert write(homeroom, child, "basic/likes", "그림", "축구").status_code == 403

    # 보관한 학생의 문서는 교역자와 관리자만 연다.
    admin.post("/api/students/archive", json={"student_ids": [child]})
    assert (admin.get(f"/api/children/{child}").status_code, other.get(f"/api/children/{child}").status_code) == (200, 403)


def test_the_student_tablet_never_reaches_documents_or_classes(world: World) -> None:
    admin = world.client()
    child = add_child(admin)
    admin.post("/api/student-screen")
    assert admin.get(f"/api/children/{child}").status_code == 403
    assert admin.get("/api/classes").status_code == 403


def test_classes_are_managed_by_admins(world: World) -> None:
    admin, teacher = world.client(), world.client("teacher", "teacher")
    assert teacher.post("/api/classes", json={"name": "하늘반"}).status_code == 403
    room = admin.post("/api/classes", json={"name": "하늘반"}).json()["id"]
    assert admin.post("/api/classes", json={"name": "하늘반"}).status_code == 409
    child = add_child(admin)
    assert teacher.put(f"/api/students/{child}/class", json={"class_id": room}).status_code == 403
    assert admin.put(f"/api/students/{child}/class", json={"class_id": 999}).status_code == 404
    admin.put(f"/api/students/{child}/class", json={"class_id": room})
    assert admin.get("/api/classes").json() == [{"id": room, "name": "하늘반", "teachers": [], "students": 1}]
    assert admin.delete(f"/api/classes/{room}").status_code == 409
    admin.put(f"/api/students/{child}/class", json={"class_id": None})
    assert admin.delete(f"/api/classes/{room}").status_code == 200


def test_attendance_and_talents_come_from_their_own_records(world: World) -> None:
    admin = world.client()
    child = add_child(admin)
    sunday = read(admin, child)["auto"]["sundays"][-1]["held_on"]
    admin.put(f"/api/attendance/{child}", json={"held_on": sunday, "state": "on_time"})
    auto = read(admin, child)["auto"]
    assert len(auto["sundays"]) == 8
    assert auto["sundays"][-1] == {"held_on": sunday, "state": "on_time"}
    assert auto["sundays"][0]["state"] is None
    admin.put(f"/api/attendance/{child}", json={"held_on": sunday, "state": "absent"})
    assert read(admin, child)["auto"]["sundays"][-1]["state"] == "absent"
    assert auto["balance"] == 0


def test_only_admins_export_and_every_export_is_logged(world: World) -> None:
    admin, teacher = world.client(), world.client("teacher", "teacher")
    child = add_child(admin)
    write(admin, child, "basic/likes", None, "그림")
    assert teacher.post(f"/api/children/{child}/exports", json={"format": "json"}).status_code == 403
    sent = admin.post(f"/api/children/{child}/exports", json={"format": "json"}).json()
    assert sent["id"] == f"C-{child:04}"
    assert sent["revision"] == 1
    assert sent["basic"]["likes"] == "그림"
    admin.post(f"/api/children/{child}/exports", json={"format": "pdf"})
    with world.pool.connection() as conn:
        logged = conn.execute("select action, target from audit.access_log where action like '아이 문서 내보내기%' order by id").fetchall()
    assert [(row["action"], row["target"]) for row in logged] == [
        ("아이 문서 내보내기 json", str(child)), ("아이 문서 내보내기 pdf", str(child)),
    ]


def test_a_hundred_children_all_pass_the_form_check(world: World) -> None:
    from app.children import ChildDocument

    admin = world.client()
    for number in range(100):
        child = add_child(admin, f"가상 {number}")
        write(admin, child, "basic/likes", None, f"놀이 {number}")
        if number % 2:
            write(admin, child, "safety/allergies", None, ["땅콩"] if number % 3 else [])
    with world.pool.connection() as conn:
        bodies = conn.execute("select body from personal.child_revisions").fetchall()
    assert len(bodies) == 150
    for row in bodies:
        assert ChildDocument.model_validate(row["body"]).model_dump(mode="json", by_alias=True) == row["body"]


def test_admins_add_rename_and_hide_fields_without_losing_answers(world: World) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    child, second = add_child(admin), add_child(admin, "가상 하늘")
    assert teacher.post("/api/child-fields", json={"name": "학교", "kind": "text"}).status_code == 403
    school = admin.post("/api/child-fields", json={"name": "학교", "kind": "text"}).json()["id"]
    size = admin.post("/api/child-fields", json={"name": "옷 크기", "kind": "choice", "choices": ["S", "M"]}).json()["id"]
    moved = admin.post("/api/child-fields", json={"name": "등록일", "kind": "date"}).json()["id"]
    assert admin.post("/api/child-fields", json={"name": "학교", "kind": "text"}).status_code == 409
    assert admin.post("/api/child-fields", json={"name": "색", "kind": "choice"}).status_code == 422
    assert write(admin, child, f"custom/{school}", None, " 가상초등학교 ").status_code == 200
    assert write(admin, child, f"custom/{size}", None, "XL").status_code == 422
    assert write(admin, child, f"custom/{size}", None, "M").status_code == 200
    assert write(admin, child, f"custom/{moved}", None, "봄").status_code == 422
    assert write(admin, child, f"custom/{moved}", None, "2027-03-01").status_code == 200
    page, other = read(admin, child), read(admin, second)
    assert [field["name"] for field in other["custom_fields"]] == ["학교", "옷 크기", "등록일"]
    assert page["document"]["custom"] == {str(school): "가상초등학교", str(size): "M", str(moved): "2027-03-01"}
    assert (page["filled"], page["fields"], other["filled"]) == (3, 17, 0)

    # 선택 목록에서 빠진 값과 숨긴 칸의 값도 문서에 남는다.
    admin.put(f"/api/child-fields/{size}", json={"name": "티셔츠", "choices": ["S"]})
    admin.put(f"/api/child-fields/{school}", json={"name": "다니는 학교", "hidden": True})
    page = read(admin, child)
    assert str(school) not in page["document"]["custom"] and page["document"]["custom"][str(size)] == "M"
    assert write(admin, child, f"custom/{school}", "가상초등학교", None).status_code == 404
    write(admin, child, "basic/likes", None, "그림")
    exported = admin.post(f"/api/children/{child}/exports", json={"format": "json"}).json()
    assert exported["custom"]["다니는 학교"] == "가상초등학교"
    admin.put(f"/api/child-fields/{school}", json={"name": "학교"})
    assert read(admin, child)["document"]["custom"][str(school)] == "가상초등학교"
    assert write(admin, child, f"custom/{school}", "가상초등학교", None).status_code == 200
    assert str(school) not in read(admin, child)["document"]["custom"]


def test_the_church_adds_its_own_kinds_of_records(world: World) -> None:
    admin = world.client()
    child = add_child(admin)
    path = f"/api/children/{child}/records"
    assert read(admin, child)["record_types"] == ["일상", "기도 제목", "상담", "심방"]
    call = {**VISIT, "type": "전화"}
    assert admin.post(path, json=call).status_code == 422
    kinds = {"records": ["일상", "전화", "심방"], "receipts": ["식비", "기타"]}
    assert admin.put("/api/settings/choices", json=kinds).status_code == 200
    assert read(admin, child)["record_types"] == kinds["records"]
    assert admin.post(path, json=call).status_code == 201
    # 목록에서 빼도 이미 적은 기록은 그대로 열리고 고칠 수 있다.
    assert admin.put("/api/settings/choices", json={**kinds, "records": ["일상"]}).status_code == 200
    assert admin.post(path, json=call).status_code == 422
    assert [record["type"] for record in read(admin, child)["document"]["records"]] == ["전화"]
    assert write(admin, child, "basic/likes", None, "그림").status_code == 200


@pytest.mark.parametrize("records", [[], ["심방"], ["일상", "일상"], ["일상", " "], ["일상", "가" * 21], ["일상", *map(str, range(20))]])
def test_wrong_kinds_of_records_are_refused(world: World, records: list[str]) -> None:
    answer = world.client().put("/api/settings/choices", json={"records": records, "receipts": ["기타"]})
    assert answer.status_code == 422, answer.text
