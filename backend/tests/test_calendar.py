"""행사 캘린더와 연간 일정표: 표를 넣으면 바로 등록되고, 한 번에 취소되고, 두 번 넣어도 중복되지 않는다."""

import io
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import ai, plan, plan_scan
from app.ai import AiSettings, Desk, Gemini
from app.deps import today
from ai_help import FakeModel, ok, turn_on
from calendar_help import ANSWER, HEADER, TITLE, answer, lines, pasted, scanned, shapes, workbook
from conftest import World
from demo.seed import simple_pdf

TABLE = "/api/calendar/imports/table"
FILES = "/api/calendar/imports/files"


@pytest.fixture
def admin(world: World) -> TestClient:
    return world.client()


def shown(client: TestClient, year: int = 2027) -> list[dict[str, Any]]:
    return ok(client.get(f"/api/calendar?year={year}"))["items"]  # type: ignore[no-any-return]


def find(client: TestClient, title: str) -> dict[str, Any]:
    [found] = [each for each in shown(client) if each["title"] == title]
    return found


def put(client: TestClient, rows: list[list[str]] | None = None, **more: Any) -> dict[str, Any]:
    return ok(client.post(TABLE, json={"text": pasted(rows), **more}))  # type: ignore[no-any-return]


def small(*rows: list[str], title: str = TITLE) -> list[list[str]]:
    return [[title], HEADER, *rows]


def body(title: str = "가상 회의", **more: Any) -> dict[str, Any]:
    return {"title": title, "kind": "staff", "starts_on": "2027-04-20", "ends_on": "2027-04-21", "dated": True, "tentative": False, "note": "", **more}


def png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (900, 1200), "white").save(out, "PNG")
    return out.getvalue()


# 표 읽기


def test_a_pasted_table_becomes_the_calendar(admin: TestClient) -> None:
    result = put(admin)
    assert shapes(shown(admin)) == answer()
    assert (result["year"], result["title"], result["added"], result["already"]) == (2027, TITLE, len(answer()), 0)
    # 표의 줄은 8월 15일인데 괄호는 8월 14일이다.
    [asked] = [each for each in result["plans"] if each["checks"]]
    assert (asked["title"], asked["starts_on"]) == ("저학년 원데이 캠프", "2027-08-14") and "8월 15일" in asked["checks"][0]
    assert result["monthly"] == ["공과 모임(학년별/반별 공과)"] and result["left_out"] == [] and result["warning"] is None


def test_an_excel_file_gives_the_same_calendar(admin: TestClient) -> None:
    result = ok(admin.post(FILES, files={"files": ("계획안.xlsx", workbook())}))
    assert shapes(shown(admin)) == answer() and result["added"] == len(answer())


def test_the_prepared_answer_matches_the_table(admin: TestClient) -> None:
    """같은 등록 경로를 쓰므로 명령으로 등록한 뒤 표를 넣으면 새로 등록할 것이 없다."""
    table = plan.from_file(ANSWER)
    assert {(each.title, str(each.starts_on)) for each in table.plans} == {(title, day) for title, _, day, *_ in answer()}


def test_the_same_table_twice_adds_nothing(admin: TestClient) -> None:
    put(admin)
    again = put(admin)
    assert (again["added"], again["already"], again["left_out"]) == (0, len(answer()), []) and shapes(shown(admin)) == answer()
    assert len(shown(admin)) == len(answer())


def test_the_year_is_asked_when_the_table_has_none(admin: TestClient) -> None:
    rows = lines()[1:]
    asked = ok(admin.post(TABLE, json={"text": pasted(rows)}))
    assert asked["needs_year"] and asked["years"] == [today().year, today().year + 1] and shown(admin) == []
    ok(admin.post(TABLE, json={"text": asked["text"], "unsure": asked["unsure"], "year": 2027}))
    assert shapes(shown(admin)) == answer()
    # 파일 이름에 연도가 있으면 묻지 않는다.
    book = ok(admin.post(FILES, files={"files": ("2027 계획.xlsx", workbook())}))
    assert book["already"] == len(answer())


def test_a_wrong_year_is_easy_to_notice(admin: TestClient) -> None:
    result = put(admin, small(["1", "3", "", "가상 예배", ""], ["", "10", "", "가상 찬양", ""], ["", "17", "", "가상 놀이", ""], title="2026 계획"))
    assert "2026년이 맞는지" in result["warning"] and all(each["checks"] == [] for each in result["plans"])


def test_dates_that_are_not_sundays_or_do_not_exist_are_told(admin: TestClient) -> None:
    result = put(admin, small(
        ["2", "7", "", "가상 예배", "1) 가상 소풍(2/30)\n2) 가상 여행(2028/2/3)\n3) 가상 잔치(2/27-28)"],
        ["", "14", "", "가상 찬양", ""], ["", "15", "", "가상 놀이", ""], ["", "29", "", "가상 시장", ""],
    ))
    assert {(each["title"], each["starts_on"], each["ends_on"]) for each in result["plans"]} == {
        ("가상 예배", "2027-02-07", "2027-02-07"), ("가상 찬양", "2027-02-14", "2027-02-14"), ("가상 놀이", "2027-02-15", "2027-02-15"),
        ("가상 잔치", "2027-02-27", "2027-02-28"),
    }
    assert [(each["title"], "월요일" in each["checks"][0]) for each in result["plans"] if each["checks"]] == [("가상 놀이", True)]
    why = {each["text"]: each["why"] for each in result["left_out"]}
    assert set(why) == {"가상 소풍(2/30)", "가상 여행(2028/2/3)", "가상 시장"}
    assert "없는 날짜" in why["가상 소풍(2/30)"] and "2027년" in why["가상 여행(2028/2/3)"] and "없는 날짜" in why["가상 시장"]


def test_two_cells_with_different_dates_are_told(admin: TestClient) -> None:
    result = put(admin, small(["8", "8", "", "가상 수련회(8/8-10)", "1) 가상 수련회(8/9-11)"]))
    [found] = result["plans"]
    assert (found["kind"], found["starts_on"], found["ends_on"]) == ("event", "2027-08-08", "2027-08-10")
    assert "8월 9일" in found["checks"][0]


def test_text_without_a_table_is_refused_with_a_way_out(admin: TestClient) -> None:
    for text in ("안녕하세요", "가\t나\n다\t라"):
        refused = admin.post(TABLE, json={"text": text, "year": 2027})
        assert refused.status_code == 422 and "표" in refused.json()["detail"]
    hwp = admin.post(FILES, files={"files": ("계획.hwp", b"\xd0\xcf\x11\xe0 virtual")})
    assert hwp.status_code == 422 and "PDF" in hwp.json()["detail"]


# 취소


def test_everything_can_be_cancelled_at_once(admin: TestClient) -> None:
    ok(admin.post("/api/calendar/plans", json=body()))
    before = shown(admin)
    result = put(admin)
    assert ok(admin.post(f"/api/calendar/imports/{result['id']}/undo")) == {"undone": len(answer()), "kept": []}
    assert shown(admin) == before
    # 실행 취소를 다시 되돌릴 수 있고, 새로 넣을 수도 있다.
    ok(admin.post(f"/api/calendar/imports/{result['id']}/redo"))
    assert shapes(shown(admin)) == answer() | shapes(before)
    ok(admin.post(f"/api/calendar/imports/{result['id']}/undo"))
    assert put(admin)["added"] == len(answer())
    assert admin.post(f"/api/calendar/imports/{result['id']}/redo").status_code == 409


def test_cancelling_keeps_what_people_changed(admin: TestClient) -> None:
    result = put(admin)
    camp, party = find(admin, "저학년 원데이 캠프"), find(admin, "달란트 축제")
    ok(admin.put(f"/api/calendar/plans/{camp['id']}", json=body("저학년 원데이 캠프", kind="event", starts_on="2027-08-21", ends_on="2027-08-21")))
    ok(admin.post(f"/api/calendar/plans/{party['id']}/event"))
    ok(admin.delete(f"/api/calendar/plans/{find(admin, '졸업 예배')['id']}"))
    undone = ok(admin.post(f"/api/calendar/imports/{result['id']}/undo"))
    assert undone["undone"] == len(answer()) - 3 and undone["kept"] == ["저학년 원데이 캠프", "달란트 축제"]
    assert {each["title"] for each in shown(admin)} == {"저학년 원데이 캠프", "달란트 축제"}


def test_a_changed_or_deleted_plan_is_left_alone_by_the_same_table(admin: TestClient) -> None:
    put(admin)
    camp, last = find(admin, "저학년 원데이 캠프"), find(admin, "졸업 예배")
    ok(admin.put(f"/api/calendar/plans/{camp['id']}", json=body("저학년 원데이 캠프", kind="event", starts_on="2027-08-21", ends_on="2027-08-21")))
    ok(admin.delete(f"/api/calendar/plans/{last['id']}"))
    again = put(admin)
    assert again["added"] == 0 and len([each for each in shown(admin) if "캠프" in each["title"]]) == 1
    left = {each["text"]: each for each in again["left_out"]}
    assert "고친" in left["저학년 원데이 캠프"]["why"] and "삭제" in left["졸업 예배"]["why"]
    assert all(each["title"] != "졸업 예배" for each in shown(admin))
    ok(admin.post(f"/api/calendar/plans/{left['졸업 예배']['plan_id']}/restore"))
    assert find(admin, "졸업 예배")["starts_on"] == "2027-12-26"


def test_a_check_is_cleared_and_can_come_back(admin: TestClient) -> None:
    result = admin.post("/api/calendar/imports/table", json={"text": pasted()}).json()
    [asked] = [each for each in result["plans"] if each["checks"]]
    body = {name: asked[name] for name in ("title", "kind", "starts_on", "ends_on", "dated", "tentative", "note")}
    path = f"/api/calendar/plans/{asked['id']}"
    left = lambda: [each["checks"] for each in admin.get(f"/api/calendar/imports/{result['id']}").json()["plans"] if each["checks"]]
    assert admin.put(path, json=body).status_code == 200 and left() == []
    assert admin.put(path, json=body | {"checks": asked["checks"]}).status_code == 200 and left() == [asked["checks"]]


def test_a_new_date_for_the_same_title_is_told(admin: TestClient) -> None:
    put(admin, small(["11", "14", "", "달란트 축제", ""]))
    result = put(admin, small(["11", "21", "", "달란트 축제 / 생일 축하", ""]))
    [asked] = [each for each in result["plans"] if each["checks"]]
    assert asked["title"] == "달란트 축제" and "11월 14일" in asked["checks"][0]


# 일정 한 건


def test_plans_are_added_moved_and_deleted_with_a_way_back(admin: TestClient) -> None:
    made = ok(admin.post("/api/calendar/plans", json=body()))["id"]
    ok(admin.put(f"/api/calendar/plans/{made}", json=body(starts_on="2027-04-27", ends_on="2027-04-28", note="장소 미정")))
    assert (find(admin, "가상 회의")["starts_on"], find(admin, "가상 회의")["note"]) == ("2027-04-27", "장소 미정")
    ok(admin.delete(f"/api/calendar/plans/{made}"))
    assert shown(admin) == [] and admin.put(f"/api/calendar/plans/{made}", json=body()).status_code == 409
    ok(admin.post(f"/api/calendar/plans/{made}/restore"))
    assert find(admin, "가상 회의")["id"] == made
    assert admin.post("/api/calendar/plans", json=body(ends_on="2027-04-01")).status_code == 422
    assert admin.post("/api/calendar/plans", json=body(title=" ")).status_code == 422


def test_a_plan_without_a_date_belongs_to_its_month(admin: TestClient) -> None:
    ok(admin.post("/api/calendar/plans", json=body(dated=False, starts_on="2027-03-15", ends_on="2027-03-20")))
    found = find(admin, "가상 회의")
    assert (found["dated"], found["starts_on"], found["ends_on"]) == (False, "2027-03-01", "2027-03-01")
    refused = admin.post(f"/api/calendar/plans/{found['id']}/event")
    assert refused.status_code == 409 and "날짜" in refused.json()["detail"]


def test_plans_near_the_new_year_are_shown_in_both_years(admin: TestClient) -> None:
    ok(admin.post("/api/calendar/plans", json=body(starts_on="2027-12-30", ends_on="2028-01-02")))
    assert [len(shown(admin, year)) for year in (2026, 2027, 2028)] == [0, 1, 1]


def test_only_people_in_charge_change_the_calendar(world: World, admin: TestClient) -> None:
    result, teacher = put(admin), world.client("park", "teacher")
    seen = ok(teacher.get("/api/calendar?year=2027"))
    assert shapes(seen["items"]) == answer() and seen["can_edit"] is False
    plan_id = seen["items"][0]["id"]
    tries = [
        ("POST", "/api/calendar/plans", body()), ("PUT", f"/api/calendar/plans/{plan_id}", body()), ("DELETE", f"/api/calendar/plans/{plan_id}", None),
        ("POST", f"/api/calendar/plans/{plan_id}/restore", None), ("POST", f"/api/calendar/plans/{plan_id}/event", None), ("POST", TABLE, {"text": ""}),
        ("POST", FILES, None), ("GET", "/api/calendar/imports", None), ("GET", f"/api/calendar/imports/{result['id']}", None),
        ("POST", f"/api/calendar/imports/{result['id']}/undo", None), ("POST", f"/api/calendar/imports/{result['id']}/redo", None),
    ]
    assert {teacher.request(method, path, json=sent).status_code for method, path, sent in tries} == {403}
    for role in ("events", "pastor"):
        helper = world.client(role, "teacher")
        with world.pool.connection() as conn:
            conn.execute("insert into teacher_roles (teacher_id, role) select id, %s from teachers where login_id = %s", (role, role))
        assert ok(helper.get("/api/calendar?year=2027"))["can_edit"] is True
        ok(helper.post("/api/calendar/plans", json=body(f"가상 {role}")))


# 행사와 연결


def test_a_plan_becomes_an_event_once(admin: TestClient) -> None:
    put(admin)
    camp = find(admin, "고학년 여름 수련회")
    event = ok(admin.post(f"/api/calendar/plans/{camp['id']}/event"))["event_id"]
    assert ok(admin.post(f"/api/calendar/plans/{camp['id']}/event"))["event_id"] == event
    [made] = ok(admin.get("/api/events"))["events"]
    assert (made["name"], made["held_on"], made["ends_on"], len(made["tasks"])) == ("고학년 여름 수련회", "2027-08-08", "2027-08-10", 3)
    assert shapes(shown(admin)) == answer() and find(admin, "고학년 여름 수련회")["event_id"] == event
    # 날짜는 행사에서 바꾸고 달력이 따라간다.
    assert admin.put(f"/api/calendar/plans/{camp['id']}", json=body()).status_code == 409
    assert admin.delete(f"/api/calendar/plans/{camp['id']}").status_code == 409
    ok(admin.put(f"/api/events/{event}", json={"name": "고학년 수련회", "held_on": "2027-08-15"}))
    moved = find(admin, "고학년 수련회")
    assert (moved["starts_on"], moved["ends_on"]) == ("2027-08-15", "2027-08-17")
    # 행사를 지우면 마지막 날짜의 일정으로 남는다.
    ok(admin.delete(f"/api/events/{event}"))
    left = find(admin, "고학년 수련회")
    assert (left["event_id"], left["starts_on"], left["ends_on"]) == (None, "2027-08-15", "2027-08-17")


def test_existing_events_are_on_the_calendar_once(admin: TestClient) -> None:
    old = ok(admin.post("/api/events", json={"name": "달란트축제", "held_on": "2027-11-14"}))["id"]
    assert [(each["event_id"], each["kind"]) for each in shown(admin)] == [(old, "event")]
    result = put(admin)
    assert len(shown(admin)) == len(answer()) and find(admin, "달란트축제")["event_id"] == old
    # 달력에 있는 일정과 이름, 날짜가 같은 행사를 목록에서 등록해도 하나로 이어진다.
    new = ok(admin.post("/api/events", json={"name": "고학년 여름 수련회", "held_on": "2027-08-08"}))["id"]
    assert find(admin, "고학년 여름 수련회")["event_id"] == new and len(shown(admin)) == len(answer())
    ok(admin.post(f"/api/calendar/imports/{result['id']}/undo"))
    assert {each["title"] for each in shown(admin)} == {"달란트축제", "고학년 여름 수련회"}


def test_a_title_that_cannot_name_a_folder_still_starts_an_event(admin: TestClient) -> None:
    made = ok(admin.post("/api/calendar/plans", json=body("1부/2부 연합: 가상 예배")))["id"]
    ok(admin.post(f"/api/calendar/plans/{made}/event"))
    assert ok(admin.get("/api/events"))["events"][0]["name"] == "1부 2부 연합 가상 예배"


def test_the_calendar_works_without_the_signup_module(admin: TestClient) -> None:
    ok(admin.put("/api/settings/modules", json={"on": []}))
    assert put(admin)["added"] == len(answer())


# 그림과 PDF


def test_pictures_are_read_by_the_ai_and_registered(world: World, admin: TestClient) -> None:
    turn_on(admin)
    world.ai_model = model = FakeModel(lambda _: scanned())
    admin = world.client()
    result = ok(admin.post(FILES, files=[("files", ("1.png", png(), "image/png")), ("files", ("2.png", png(), "image/png"))]))
    assert shapes(shown(admin)) == answer() and result["added"] == len(answer())
    [request] = model.requests
    assert [paper.mime for paper in request.papers] == ["image/jpeg", "image/jpeg"]
    assert "지시" in request.instructions and "따르지 않습니다" in request.instructions
    assert ok(admin.get("/api/ai/usage"))["uses"][0]["purpose"] == "calendar_table"


def test_wrong_dates_from_the_ai_are_dropped(world: World, admin: TestClient) -> None:
    turn_on(admin)
    rows = [
        {"cells": ["2", "7", "", "가상 예배", ""], "unsure": False}, {"cells": ["2", "30", "", "가상 소풍", ""], "unsure": False},
        {"cells": ["13", "1", "", "가상 시장", ""], "unsure": False}, {"cells": ["3", "7", "", "가상 여행(2031년 3월 7일)", ""], "unsure": False},
        {"cells": ["3", "14", "", "가상 잔치", ""], "unsure": True},
    ]
    world.ai_model = FakeModel(lambda _: scanned(rows=rows))
    result = ok(world.client().post(FILES, files={"files": ("표.png", png())}))
    assert [each["title"] for each in result["plans"] if not each["checks"]] == ["가상 예배"]
    [unsure] = [each for each in result["plans"] if each["checks"]]
    assert unsure["title"] == "가상 잔치" and "원본" in unsure["checks"][0]
    assert {each["text"] for each in result["left_out"]} == {"가상 소풍", "가상 시장", "가상 여행(2031년 3월 7일)"}


def test_a_year_the_ai_could_not_read_is_asked_without_paying_twice(world: World, admin: TestClient) -> None:
    turn_on(admin)
    world.ai_model = model = FakeModel(lambda _: scanned(title="2072 연간 계획안"))
    admin = world.client()
    asked = ok(admin.post(FILES, files={"files": ("표.png", png())}))
    assert asked["needs_year"]
    ok(admin.post(TABLE, json={"text": asked["text"], "unsure": asked["unsure"], "year": 2027}))
    assert shapes(shown(admin)) == answer() and len(model.requests) == 1


def test_without_the_ai_the_other_ways_are_told(admin: TestClient) -> None:
    refused = admin.post(FILES, files={"files": ("표.png", png())})
    assert refused.status_code == 409
    assert "사용하지 않는 상태" in refused.json()["detail"] and "붙여 넣" in refused.json()["detail"]


def test_a_pdf_is_sent_as_it_is_with_its_pages_paid(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        text = json.dumps(scanned(), ensure_ascii=False)
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 1500, "candidatesTokenCount": 2000},
        })

    paper = simple_pdf(["2027 가상 계획안"])
    with world.pool.connection() as conn:
        desk = Desk(conn, Gemini("virtual-key", "gemini-3.5-flash", httpx.Client(transport=httpx.MockTransport(handler))), AiSettings("gemini"), None)
        rows, unsure = plan_scan.read(desk, [("계획.pdf", paper)])
    assert rows[0] == [TITLE] and rows[1] == HEADER and unsure == []
    [file, text] = seen[0]["contents"][0]["parts"]
    assert file["inlineData"]["mimeType"] == "application/pdf" and "자료" in text["text"]
    assert ai.Paper.pdf(paper).tokens == ai.PDF_PAGE_TOKENS


def test_files_that_cannot_be_read_are_refused_before_the_ai(world: World, admin: TestClient) -> None:
    turn_on(admin)
    world.ai_model = model = FakeModel(lambda _: scanned())
    admin = world.client()
    for files, words in (
        ([("a.png", b"virtual")], "그림"), ([("a.pdf", b"%PDF-1.4 virtual")], "PDF"), ([("a.pdf", simple_pdf([]) + b"/Type /Page " * 20)], "쪽"),
        ([("a.png", png())] * 5, "4개"), ([("a.xlsx", workbook()), ("a.png", png())], "엑셀"), ([("a.xlsx", b"PK virtual")], "엑셀"),
    ):
        refused = admin.post(FILES, files=[("files", each) for each in files])
        assert refused.status_code == 422 and words in refused.json()["detail"], refused.text
    assert model.requests == []


# 명령


def run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], world: World, *args: str) -> str:
    for name, value in (("DATABASE_URL", world.settings.database_url), ("FACE_KEY", world.settings.face_key)):
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(sys, "argv", ["plan", str(Path(plan.__file__).parents[1] / "plans" / "2027.json"), *args])
    plan.main()
    return capsys.readouterr().out


def test_the_command_registers_once_and_never_brings_back(
    world: World, admin: TestClient, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert f"{len(answer())}건을 등록했습니다" in run(monkeypatch, capsys, world)
    assert shapes(shown(admin)) == answer()
    assert "새로 등록한 일정이 없습니다" in run(monkeypatch, capsys, world)
    [made] = ok(admin.get("/api/calendar/imports"))
    # 표를 직접 넣어도 이미 있는 것으로 안다.
    assert put(admin)["added"] == 0
    gone = find(admin, "졸업 예배")
    ok(admin.delete(f"/api/calendar/plans/{gone['id']}"))
    run(monkeypatch, capsys, world)
    assert len(shown(admin)) == len(answer()) - 1
    ok(admin.post(f"/api/calendar/imports/{made['id']}/undo"))
    assert "취소한 기록" in run(monkeypatch, capsys, world) and shown(admin) == []
    run(monkeypatch, capsys, world, "--again")
    assert len(shown(admin)) == len(answer()) - 1
