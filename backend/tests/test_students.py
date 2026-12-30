"""학생 명단 관리: 엑셀 등록, 반 이동, 진급, 보관, 병합, 영구 삭제."""

import io
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app import merge
from conftest import PASSWORD, TODAY, World, enroll, picture

SIGNED = "2026-12-01"


@pytest.fixture(autouse=True)
def in_december(monkeypatch: pytest.MonkeyPatch) -> None:
    for place in ("app.api.today", "app.api_students.today", "app.students.today", "app.roster_file.today", "app.children.today"):
        monkeypatch.setattr(place, lambda: TODAY)


def add(admin: TestClient, name: str, grade: int = 3, newcomer: bool = False) -> int:
    body = {"name": name, "grade": grade, "consent_signed_on": SIGNED, "newcomer": newcomer}
    return int(admin.post("/api/students", json=body).json()["id"])


def names(admin: TestClient) -> list[str]:
    return [row["name"] for row in admin.get("/api/students").json()]


def sheet(*rows: tuple[Any, ...], header: tuple[str, ...] = ("이름", "학년", "반", "동의서 날짜")) -> dict[str, Any]:
    book = Workbook()
    for row in (header, *rows):
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return {"file": ("명단.xlsx", out.getvalue(), "application/octet-stream")}


def scalar(world: World, query: str) -> Any:
    with world.pool.connection() as conn:
        row = conn.execute(query).fetchone()  # type: ignore[arg-type]
        assert row is not None
        return next(iter(row.values()))


# 수정과 반 이동


def test_edit_and_move_many_at_once(world: World) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    first, second = add(admin, "가상 하늘"), add(admin, "가상 바다")
    room = admin.post("/api/classes", json={"name": "하늘반"}).json()["id"]
    assert admin.put(f"/api/students/{first}", json={"name": "가상 노을", "grade": 5}).status_code == 200
    assert admin.put(f"/api/students/{first}", json={"name": "가상 노을", "grade": 9}).status_code == 422
    assert admin.put("/api/students/999", json={"name": "가상", "grade": 5}).status_code == 404
    move = {"student_ids": [first, second], "class_id": room}
    assert teacher.post("/api/students/move", json=move).status_code == 403
    assert admin.post("/api/students/move", json=move).status_code == 200
    rows = {row["name"]: row for row in admin.get("/api/students").json()}
    assert (rows["가상 노을"]["grade"], rows["가상 노을"]["class_name"], rows["가상 바다"]["class_name"]) == (5, "하늘반", "하늘반")
    # 한 명이라도 없으면 아무도 옮기지 않는다.
    assert admin.post("/api/students/move", json={"student_ids": [first, 999], "class_id": None}).status_code == 409
    assert admin.get("/api/classes").json()[0]["students"] == 2


# 엑셀


def test_the_form_can_be_filled_in_and_read_back(world: World) -> None:
    admin = world.client()
    made = admin.get("/api/students/form.xlsx")
    book = load_workbook(io.BytesIO(made.content))
    assert [cell.value for cell in book.worksheets[0][1]] == ["이름", "학년", "반", "동의서 날짜"]
    book.worksheets[0].append(["가상 하늘", 3, None, date(2026, 12, 1)])
    out = io.BytesIO()
    book.save(out)
    preview = admin.post("/api/students/import/preview", files={"file": ("a.xlsx", out.getvalue())}).json()
    assert (preview["ready"], preview["problems"]) == (1, 0)


def test_a_preview_alone_saves_nothing(world: World) -> None:
    admin = world.client()
    admin.post("/api/classes", json={"name": "하늘반"})
    before = scalar(world, "select count(*) from audit.access_log where action = '학생 등록'")
    preview = admin.post("/api/students/import/preview", files=sheet(("가상 하늘", "3학년", "하늘반", "2026. 12. 1."), ("가상 바다", 4, None, date(2026, 12, 2))))
    assert preview.json()["ready"] == 2
    assert names(admin) == []
    assert scalar(world, "select count(*) from audit.access_log where action = '학생 등록'") == before

    assert admin.post("/api/students/import", json={"rows": preview.json()["rows"]}).json() == {"added": 2}
    rows = admin.get("/api/students").json()
    assert [(row["name"], row["grade"], row["class_name"]) for row in rows] == [("가상 하늘", 3, "하늘반"), ("가상 바다", 4, None)]


def test_every_wrong_line_is_explained_and_blocks_the_import(world: World) -> None:
    admin = world.client()
    add(admin, "가상 하늘", 3)
    files = sheet(
        ("가상 하늘", 3, None, SIGNED), (None, 3, None, SIGNED), ("가상 가", 9, None, SIGNED), ("가상 나", 3, "없는반", SIGNED),
        ("가상 다", 3, None, None), ("가상 라", 3, None, "2999-01-01"), ("가상 마", 3, None, "2026-13-01"), (None, None, None, None), ("가상 바", "삼", None, SIGNED),
    )
    preview = admin.post("/api/students/import/preview", files=files).json()
    problems = {row["line"]: row["problems"] for row in preview["rows"]}
    assert problems[2] == [] and "이미 있습니다" in preview["rows"][0]["notes"][0]
    assert all(problems[line] for line in (3, 4, 5, 6, 7, 8, 10)) and 9 not in problems
    assert (preview["ready"], preview["problems"]) == (1, 7)
    refused = admin.post("/api/students/import", json={"rows": preview["rows"]})
    assert refused.status_code == 422 and "3번째 줄" in refused.json()["detail"]
    assert names(admin) == ["가상 하늘"]


def test_other_files_are_refused(world: World) -> None:
    admin = world.client()
    for files in ({"file": ("a.xlsx", b"not excel")}, {"file": ("a.xls", b"\xd0\xcf\x11\xe0")}, {"file": ("a.hwp", b"x")}, sheet()):
        assert admin.post("/api/students/import/preview", files=files).status_code == 422
    assert world.client("park", "teacher").post("/api/students/import/preview", files=sheet()).status_code == 403


# 진급과 보관


def test_new_year_moves_classes_and_archives_graduates(world: World) -> None:
    admin = world.client()
    top, low = add(admin, "가상 육학년", 6), add(admin, "가상 일학년", 1)
    room = admin.post("/api/classes", json={"name": "2학년반"}).json()["id"]
    assert admin.get("/api/students/promotion").json()["graduates"] == []
    plan = admin.get("/api/students/promotion?year=2027").json()
    assert [(row["name"], row["grade"]) for row in plan["students"]] == [("가상 일학년", 2)]
    assert [row["name"] for row in plan["graduates"]] == ["가상 육학년"]
    placements = [{"student_id": low, "class_id": room}]
    assert admin.post("/api/students/promotion", json={"placements": placements, "archive": [low]}).status_code == 409
    assert admin.post("/api/students/promotion", json={"placements": placements, "archive": [top]}).status_code == 200
    [left] = admin.get("/api/students").json()
    assert (left["name"], left["class_name"]) == ("가상 일학년", "2학년반")


def test_archived_students_leave_every_list_and_come_back(world: World) -> None:
    admin = world.client()
    student = enroll(admin, "가상 하늘", 6, hair=0)
    admin.put(f"/api/attendance/{student}", json={"held_on": "2026-12-20", "state": "on_time"})
    admin.post("/api/talents/grants", json={"target": {"kind": "everyone"}, "amount": 3, "reason": "출석"})
    assert admin.post("/api/students/archive", json={"student_ids": [student]}).status_code == 200
    world.drive.put("261220", "a", picture(0))
    world.sync()
    tablet = world.client("tablet", role="tablet")

    def lists() -> list[Any]:
        return [
            names(admin), admin.get("/api/attendance?held_on=2026-12-20").json(), admin.get("/api/talents").json()["wallets"],
            tablet.get("/api/tablet/students?grade=6").json(), admin.get("/api/newcomers").json()["mates"],
            admin.get("/api/gallery?by=person").json(), admin.get("/api/awards/2026-12").json()["candidates"]["perfect"],
        ]

    assert lists() == [[]] * 7
    assert tablet.post("/api/tablet/enter", json={"student_id": student}).status_code == 404
    seen = tablet.post("/api/tablet/identify", files={"photo": ("f.jpg", picture(0), "image/jpeg")}).json()
    assert seen["seen"] == "stranger"
    assert [row["name"] for row in admin.get("/api/students/archived").json()] == ["가상 하늘"]
    assert admin.post("/api/students/archive", json={"student_ids": [student]}).status_code == 409

    admin.post("/api/students/unarchive", json={"student_ids": [student]})
    admin.post("/api/faces/rescan")
    world.sync()
    assert all(lists())


# 병합


def test_merge_covers_every_table_that_points_at_a_student(world: World) -> None:
    """학생을 가리키는 표를 새로 만들고 merge.py를 고치지 않으면 여기에서 실패한다."""
    with world.pool.connection() as conn:
        tables = conn.execute(
            """select distinct c.conrelid::regclass::text as name from pg_constraint c
               where c.contype = 'f' and c.confrelid = any(array['students', 'photo_consents', 'face_login_consents', 'newcomers']::regclass[])"""
        ).fetchall()
    source = open(merge.__file__, encoding="utf-8").read() + "photo_consents face_login_consents"
    assert [row["name"] for row in tables if row["name"] not in source] == []


def test_merge_keeps_everything_from_both(world: World) -> None:
    admin = world.client()
    keep, gone = enroll(admin, "가상 하늘", 3, hair=0), enroll(admin, "가상 하늘", 3, hair=1)
    mark = lambda who, day, state: admin.put(f"/api/attendance/{who}", json={"held_on": day, "state": state})  # noqa: E731
    mark(keep, "2026-12-06", "late"), mark(gone, "2026-12-06", "on_time")
    mark(keep, "2026-12-13", "on_time"), mark(gone, "2026-12-13", "late")
    mark(gone, "2026-12-20", "late")
    for who, amount in ((keep, 3), (gone, 4)):
        admin.post("/api/talents/grants", json={"target": {"kind": "student", "student_id": who}, "amount": amount, "reason": "암송"})
    world.drive.put("261220", "mine", picture(0))
    world.drive.put("261220", "other", picture(1))
    world.drive.put("261220", "both", picture(0, 1))
    world.sync()
    admin.put(f"/api/students/{gone}/consents/face", json={"signed_on": "2026-12-05"})
    admin.put(f"/api/students/{gone}/pictures", json={"pictures": [1, 2, 3]})

    def write(who: int, field: str, value: Any) -> None:
        assert admin.put(f"/api/children/{who}/fields/{field}", json={"before": None, "after": value}).status_code == 200

    write(keep, "basic/guardian", "어머니"), write(gone, "basic/guardian", "아버지"), write(gone, "basic/likes", "축구")
    write(keep, "safety/allergies", ["땅콩"]), write(gone, "safety/allergies", ["우유"])
    for who in (keep, gone):
        admin.post(f"/api/children/{who}/records", json={"type": "심방", "date": "2026-12-20", "text": f"기록 {who}", "next": None})

    preview = admin.get(f"/api/students/merge?keep_id={keep}&remove_id={gone}").json()
    assert preview == {"attendance": 3, "talents": 4, "photos": 2, "records": 1, "conflicts": ["보호자"]}
    assert len(names(admin)) == 2
    assert admin.post("/api/students/merge", json={"keep_id": keep, "remove_id": gone}).status_code == 200

    assert [row["id"] for row in admin.get("/api/students").json()] == [keep]
    with world.pool.connection() as conn:
        days = conn.execute("select extract(day from held_on)::int as day, late from attendance order by 1").fetchall()
        assert [(row["day"], row["late"]) for row in days] == [(6, False), (13, False), (20, True)]
        assert conn.execute("select count(*)::int as n from face_login_consents").fetchone() == {"n": 1}
        assert conn.execute("select count(*)::int as n from picture_passwords").fetchone() == {"n": 1}
        assert conn.execute("select count(*)::int as n from face.templates where student_id = %s", (keep,)).fetchone() == {"n": 2}
        photos = conn.execute("select count(*)::int as n from photo_people where student_id = %s", (keep,)).fetchone()
        assert photos == {"n": 3}
        # 둘 다 나온 사진에서 고르지 않은 얼굴은 보호자 앨범에서 흐려진다.
        hidden = conn.execute("select unknown_faces from photos where drive_id = 'both'").fetchone()
        assert hidden == {"unknown_faces": 1}
    [wallet] = admin.get("/api/talents").json()["wallets"]
    assert wallet["waiting"] == 7
    page = admin.get(f"/api/children/{keep}").json()
    assert page["document"]["basic"]["guardian"] == "어머니" and page["document"]["basic"]["likes"] == "축구"
    assert page["document"]["safety"]["allergies"] == ["땅콩", "우유"]
    records = page["document"]["records"]
    assert {r["text"] for r in records} == {f"기록 {keep}", f"기록 {gone}"} and len({r["id"] for r in records}) == 2
    history = admin.get(f"/api/children/{keep}/history").json()
    assert len(history) == 3 + 4 + 1 and history[0]["change"] == "중복 학생 문서 병합"
    assert admin.get(f"/api/children/{keep}/history/{page['revision'] - 1}").json()["basic"]["guardian"] == "아버지"


def test_merge_respects_a_withdrawn_consent(world: World) -> None:
    admin = world.client()
    keep, gone = enroll(admin, "가상 하늘", 3, hair=0), add(admin, "가상 하늘")
    admin.put(f"/api/students/{gone}/consents/photo", json={"signed_on": SIGNED})
    admin.delete(f"/api/students/{gone}/consents/photo")
    admin.post("/api/students/merge", json={"keep_id": keep, "remove_id": gone})
    [student] = admin.get("/api/students").json()
    assert (student["photo_consent"], student["faces"]) == (None, 0)


def test_merge_moves_newcomers_and_their_mates(world: World) -> None:
    admin = world.client()
    keep, gone = add(admin, "가상 육학년", 6), add(admin, "가상 육학년", 6)
    friend, again = add(admin, "가상 새벽", 2, newcomer=True), add(admin, "가상 새벽", 2, newcomer=True)
    for week in range(1, 5):
        assert admin.post(f"/api/newcomers/{friend}/weeks/{week}/complete").status_code == 200
    admin.post(f"/api/newcomers/{again}/weeks/1")
    admin.post(f"/api/newcomers/{friend}/mate", json={"mate_id": gone})
    assert admin.post("/api/students/merge", json={"keep_id": keep, "remove_id": gone}).status_code == 200
    assert admin.post("/api/students/merge", json={"keep_id": again, "remove_id": friend}).status_code == 200
    with world.pool.connection() as conn:
        assert conn.execute("select student_id, mate_id from newcomers").fetchall() == [{"student_id": again, "mate_id": keep}]
        assert conn.execute("select count(completer)::int as n from welcome_weeks where student_id = %s", (again,)).fetchone() == {"n": 4}
    assert admin.post("/api/students/merge", json={"keep_id": keep, "remove_id": keep}).status_code == 409


# 영구 삭제


def test_erasing_needs_the_name_and_the_password(world: World) -> None:
    admin = world.client()
    student, other = enroll(admin, "가상 하늘", 3, hair=0), enroll(admin, "가상 바다", 3, hair=1)
    world.drive.put("261220", "both", picture(0, 1))
    world.sync()
    admin.post("/api/talents/grants", json={"target": {"kind": "student", "student_id": student}, "amount": 3, "reason": "암송"})
    admin.post("/api/talents/grants", json={"target": {"kind": "everyone"}, "amount": 1, "reason": "출석"})
    path = f"/api/students/{student}/erase"
    assert admin.post(path, json={"name": "가상 바다", "password": PASSWORD}).status_code == 422
    assert admin.post(path, json={"name": "가상 하늘", "password": "틀림"}).status_code == 403
    assert len(names(admin)) == 2
    assert admin.post(path, json={"name": "가상 하늘", "password": PASSWORD}).status_code == 200
    assert [row["id"] for row in admin.get("/api/students").json()] == [other]
    with world.pool.connection() as conn:
        assert conn.execute("select distinct student_id from face.templates").fetchall() == [{"student_id": other}]
        assert conn.execute("select unknown_faces from photos").fetchone() == {"unknown_faces": 1}
        # 이름이 적힌 달란트 기록도 남지 않는다.
        assert conn.execute("select target from talent_batches").fetchall() == [{"target": "전체"}]
