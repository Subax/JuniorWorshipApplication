"""명단 읽기: AI에는 표의 모양만 가고, 어떤 모양의 엑셀이든 사람이 확인할 수 있는 명단이 된다."""

import json
import random
import re
from datetime import date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import roster_ai, roster_book, roster_shape, roster_table
from app.ai import ModelError
from app.forms import Refused
from app.roster_book import Page
from ai_help import FakeModel, Given, ok, turn_on
from conftest import TODAY, World
from roster_help import SECRETS, by_class, table, upload, workbook
from test_students import names, sheet

SIGNED = "2026-12-01"


@pytest.fixture(autouse=True)
def in_december(monkeypatch: pytest.MonkeyPatch) -> None:
    for place in ("app.api.today", "app.api_students.today", "app.roster_file.today", "app.children.today"):
        monkeypatch.setattr(place, lambda: TODAY)


def preview(admin: TestClient, data: bytes, tables: Any = None, name: str = "명단.xlsx") -> dict[str, Any]:
    return dict(ok(admin.post("/api/students/import/preview", **upload(data, name, tables))))


def read(*lines: list[Any], title: str = "Sheet1", merged: tuple[str, ...] = (), rooms: tuple[str, ...] = ()) -> list[roster_table.Student]:
    """AI 없이 규칙으로 읽는다."""
    pages = roster_book.read("a.xlsx", workbook((title, list(lines), list(merged))))
    return roster_table.students(pages, roster_table.guess(pages, list(rooms)), list(rooms), TODAY.year)[0]


def shapes(data: bytes) -> str:
    return "\n".join(roster_shape.describe(roster_book.read("a.xlsx", data)))


# AI에 보내는 것


CLASS_TABLES = {
    "tables": [
        table(1, 4, 5, 7, "other", "name", "grade", "birthday", "guardian", "phone", "other", label=1, class_from="sheet", grade_from="column"),
        table(2, 4, 5, 6, "other", "name", "grade", "birthday", "guardian", "phone", "health_note", label=1, class_from="label", grade_from="column"),
    ]
}


def test_only_the_shape_of_the_table_leaves_the_mac(world: World) -> None:
    world.ai_model = model = FakeModel(lambda _: CLASS_TABLES)
    admin = world.client()
    turn_on(admin)
    found = preview(admin, by_class(), name="가온유 명단.xlsx")
    [request] = model.requests
    whole = request.instructions + request.content + json.dumps(request.schema, ensure_ascii=False)
    for secret in SECRETS:
        if secret not in ("사랑", "010", "2017", "2016", "2026"):  # 시키는 말의 설명에도 있는 말
            assert secret not in whole, secret
        assert secret not in request.content, secret
    [first, _] = json.loads(request.content)["자료"]
    assert first["종류"] == "시트 1" and first["글"].splitlines() == [
        "시트 이름: [반꼴]",
        "1줄: 1~7=[수]년 [학년꼴] [반꼴] 명단 (담임: [이름꼴])",
        "3줄: 1=번호 2=성명 3=학년 4=생년월일 5~6=보호자 7=특이사항",
        "4줄: 5=성함 6=연락처",
        "5~7줄: 1=[한자리수] 2=[이름꼴] 3=[학년꼴] 4=[날짜꼴] 5=[이름꼴] 6=[전화꼴] 7=[글](1줄)",
        "9줄: 1=합계 2=[한자리수]",
    ]
    assert found["how"] == "ai" and [(row["name"], row["grade"], row["class_name"]) for row in found["rows"]] == [
        ("가온유", 3, "사랑반"), ("나루", 3, "사랑반"), ("남궁가람", 3, "사랑반"), ("Emma Virtual", 4, "소망반"), ("다솜이나", 4, "소망반"),
    ]
    assert found["rows"][0]["details"] == {"birthday": "2017-03-02", "guardian": "모은정", "phone": "010-0000-1001"}
    assert found["rows"][3]["details"]["health_note"] == "귤" and found["rows"][3]["where"] == "'소망반' 시트 5번째 줄"


HIDDEN: dict[str, list[list[Any]]] = {
    "이름이 제목 줄에 있음": [["이름", "가온유", "학년"], ["나루", 3, 3]],
    "제목 줄에 띄어 쓴 이름": [["이름", "가 온 유", "학년"], ["나 루", 3, 3]],
    "두 글자, 네 글자, 다섯 글자": [["이름", "학년"], ["나루", 3], ["남궁가람", 3], ["황보가온유", 3]],
    "외국 이름": [["Name", "Grade", "Emma Virtual"], ["Emma Virtual", 3, "Нина"], ["Nguyễn Ảo", 3, "山田花子"]],
    "성이 칸 제목의 말과 같음": [["이름", "학년", "모 가온유", "부 나루"], ["모세", 3, "반 가람", "명 나루"]],
    "표 제목": [["사랑반 담임 가온유 나루선생님 010-0000-1001"], ["이름", "학년"], ["나루", 3]],
    "붙여 쓴 글": [["이름", "담임가온유", "가온유학생", "보호자나루"], ["가온유(나루동생)", 3, "가온유 엄마", "나루반"]],
    "번호": [["이름", "연락처", "비고"], ["가온유", 1000001001, "170302-3000000"], ["나루", "０１０－００００－１００１", "계좌 110-000-000000"]],
    "생일": [["이름", "생일"], ["가온유", date(2017, 3, 2)], ["나루", "17.3.2"], ["가람", 20170302], ["다솜", 170302.0], ["솔", "3월 2일생"]],
    "주소와 이메일": [["이름", "주소", "이메일"], ["가온유", "가상시 푸른구 가상로 12", "gaon@example.test"]],
    "보이지 않는 글자": [["이름", "가\u200b온유", "\u1102\u1161\u1105\u116e"], ["가\u200b온\u200b유", "ㄱㅏ온유", "①가온유"]],
}
LEAKS = re.compile(r"온유|나루|가람|다솜|모세|모 |부 |솔|황보|엄마|동생|Emma|Virtual|Нина|Nguy|山|花|1001|0302|17\.|푸른|가상|example|gaon|계좌|ㄱ|①|\d{5}")


@pytest.mark.parametrize("lines", HIDDEN.values(), ids=HIDDEN.keys())
def test_no_letter_of_a_value_is_sent(lines: list[list[Any]]) -> None:
    text = shapes(workbook(("가온유 나루", lines, []), ("Emma", [["이름"], ["가온유"]], [])))
    assert not LEAKS.search(text), text
    assert "이름" in text or "Name" in text


def test_merged_cells_and_notes_are_not_sent() -> None:
    lines: list[list[Any]] = [["가온유 가족", None, None], ["이름", "학년", "반"], ["나루", 3, "가람반"], ["다솜", 3, None]]
    text = shapes(workbook(("명단", lines, ["A1:C1", "C3:C4"])))
    assert text.splitlines() == ["시트 이름: 명단", "1줄: 1~3=[이름꼴] 가족", "2줄: 1=이름 2=학년 3=반", "3~4줄: 1=[이름꼴] 2=[한자리수] 3=[반꼴](1줄)"]


def test_random_names_never_leave() -> None:
    """성과 이름을 마구 섞어 모든 자리에 넣는다. 아는 말과 똑같은 글자만 남을 수 있다."""
    pick = random.Random(7)
    surnames = "김이박최정강조윤장임한오서신권황안송유홍고문양손배백허남심노하곽성차주우구민나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용"
    letters = "가나다라마바사아자하온유루람솜율리안준서연우진민지현수빈예은채원도윤시후건찬별솔봄결새힘찬슬기"
    for _ in range(400):
        name = pick.choice([*surnames, "남궁", "황보"]) + "".join(pick.choices(letters, k=pick.choice((1, 2, 2, 2, 3))))
        if roster_shape._known(name):
            continue
        spaced = pick.choice((name, f"{name[0]} {name[1:]}", " ".join(name)))
        lines = [[f"{spaced} 명단", None], ["이름", spaced, "보호자"], [spaced, 3, f"{name} 어머니"], [f"담임 {spaced}"], [f"{name}(형 {spaced})", "3학년", name]]
        text = shapes(workbook((f"{name} 2반"[:31], lines, ["A1:B1"])))
        assert name not in text and (spaced not in text), (name, text)
        # 남은 한글은 모두 아는 말이거나 모양의 이름이다.
        left = re.findall(r"[가-힣]+", re.sub(r"\[[^]]*\]", " ", text))
        assert all(roster_shape._known(word) or word in roster_shape._FRAME for word in left), left


def test_an_unknown_word_stops_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(roster_shape, "cell", lambda value: str(value))
    for lines in ([["이름", "학년"], ["가온유", 3]], [["이름", "연락처"], [1, "010-0000-1001"]]):
        with pytest.raises(Refused, match="보내지 않았습니다"):
            shapes(workbook(("명단", lines, [])))


def test_long_lists_are_described_in_a_few_lines() -> None:
    rows: list[list[Any]] = [["이름", "학년", "비고"]] + [["가온유" if n % 3 else "Emma", 3, None if n % 2 else "글이 길어요"] for n in range(400)]
    assert len(shapes(workbook(("명단", rows, []))).splitlines()) == 3
    mixed: list[list[Any]] = [["이름", "학년"]] + [["가온유", 3], []] * 300
    text = shapes(workbook(("명단", mixed, [])))
    assert text.endswith("나머지 줄 생략") and len(text.splitlines()) == roster_shape.MAX_DESCRIBED + 2


# 양식, AI, 규칙


def test_the_form_and_changed_tables_never_use_the_ai(world: World) -> None:
    world.ai_model = model = FakeModel()
    admin = world.client()
    turn_on(admin)
    files = sheet(("가온유", 3, None, SIGNED, "2017-03-02"), header=("이름", "학년", "반", "동의서 날짜", "생일"))
    found = ok(admin.post("/api/students/import/preview", files=files))
    assert found["how"] == "form" and found["rows"][0]["details"] == {"birthday": "2017-03-02"}
    lines: list[list[Any]] = [["가온유", "나루", 3], ["다솜", "가람", 3]]
    chosen = [table(1, 0, 1, 2, "other", "name", "grade")]
    found = preview(admin, workbook(("명단", lines, [])), chosen)
    assert found["how"] == "person" and [row["name"] for row in found["rows"]] == ["나루", "가람"]
    assert model.requests == []
    for wrong in ([table(2, 0, 1, 2, "name")], [table(1, 0, 1, 2, "name", "name")], [table(1, 3, 1, 2, "name")], [table(1, 0, 1, 2, "name"), table(1, 0, 2, 2, "name")]):
        assert admin.post("/api/students/import/preview", **upload(workbook(("명단", lines, [])), "a.xlsx", wrong)).status_code == 422
    assert admin.post("/api/students/import/preview", files=files, data={"tables": "[{}]"}).status_code == 422


BAD_ANSWERS: dict[str, Any] = {
    "없는 시트": {"tables": [table(9, 1, 2, 3, "name")]},
    "없는 줄": {"tables": [table(1, 1, 200, 300, "name")]},
    "없는 칸": {"tables": [{**table(1, 4, 5, 7), "columns": [{"at": 30, "means": "name", "unsure": False}]}]},
    "이름이 두 칸": {"tables": [table(1, 4, 5, 7, "name", "name")]},
    "빈 답": {"tables": []},
    "다른 형식": {"tables": [{"sheet": 1}]},
    "그냥 글": "가온유",
}


@pytest.mark.parametrize("answer", BAD_ANSWERS.values(), ids=BAD_ANSWERS.keys())
def test_a_wrong_answer_falls_back_to_the_rules(world: World, answer: Any) -> None:
    world.ai_model = FakeModel(lambda _: answer)
    admin = world.client()
    turn_on(admin)
    found = preview(admin, by_class())
    assert found["how"] == "rules" and found["reason"] and len(found["rows"]) == 5


def test_without_the_ai_the_rules_read_the_same_list(world: World) -> None:
    admin = world.client()
    off = preview(admin, by_class())
    assert off["how"] == "rules" and "사용하지 않는" in off["reason"]
    turn_on(admin)
    world.ai_model = model = FakeModel(fails=ModelError("AI에 연결하지 못했습니다."))
    admin = world.client()
    failed = preview(admin, by_class())
    assert len(model.requests) == 1 and failed["reason"] == "AI에 연결하지 못했습니다."
    for found in (off, failed):
        assert [(row["name"], row["grade"], row["class_name"]) for row in found["rows"]] == [
            ("가온유", 3, "사랑반"), ("나루", 3, "사랑반"), ("남궁가람", 3, "사랑반"), ("Emma Virtual", 4, "소망반"), ("다솜이나", 4, "소망반"),
        ]
        assert found["rows"][1]["details"] == {"birthday": "2017-05-04", "guardian": "구보람", "phone": "010-0000-1002"}
        assert found["left_out"] == [{"where": "'사랑반' 시트 9번째 줄", "text": "합계, 3"}, {"where": "'소망반' 시트 8번째 줄", "text": "합계, 2"}]
        [*_, last] = found["tables"][0]["columns"]
        assert (last["title"], last["example"], last["means"]) == ("특이사항", "땅콩 못 먹음", "other")


def test_the_answer_is_compared_with_the_values(world: World) -> None:
    """AI가 틀린 칸을 골랐으면 확신이 낮은 칸으로 표시한다."""
    lines: list[list[Any]] = [["이름", "학년", "연락처", "가정통신", "생일"], ["가온유", 3, "010-0000-1001", "땅콩", "2017-03-02"], ["나루", 4, "010-0000-1002", "우유", "2016-03-02"]]
    world.ai_model = FakeModel(lambda _: {"tables": [table(1, 1, 2, 3, "name", "phone", "grade", "allergies", "other", grade_from="column")]})
    admin = world.client()
    turn_on(admin)
    found = preview(admin, workbook(("명단", lines, [])))
    assert [(each["means"], each["unsure"]) for each in found["tables"][0]["columns"]] == [
        ("name", False), ("phone", True), ("grade", True), ("allergies", False), ("birthday", True),
    ]
    assert set(found["rows"][0]["unsure"]) == {"phone", "grade", "birthday"}


# 여러 모양의 명단 (AI 없이)


def flat(found: list[roster_table.Student]) -> list[tuple[Any, ...]]:
    return [(each.name, each.grade, each.class_name) for each in found]


def test_one_sheet_with_a_line_for_each_class() -> None:
    found = read(
        ["주일학교 명단"], ["이름", "학년", "연락처"], ["사랑반"], ["가온유", 3, "010-0000-1001"], ["나루", "3학년", None], [], ["◎ 소망반 (담임 김담임)"], ["다솜", "초4", None], ["계", 1],
        merged=("A3:C3", "A7:C7"),
    )
    assert flat(found) == [("가온유", 3, "사랑반"), ("나루", 3, "사랑반"), ("다솜", 4, "소망반")]


def test_tables_below_and_beside_each_other() -> None:
    below = read(["3학년 1반"], ["번호", "이름"], [1, "가온유"], [2, "나루"], [], ["3학년 2반"], ["번호", "이름"], [1, "다솜"])
    assert flat(below) == [("가온유", 3, "3학년 1반"), ("나루", 3, "3학년 1반"), ("다솜", 3, "3학년 2반")]
    beside = read(["이름", "학년", None, "이름", "학년"], ["가온유", 3, None, "나루", 4], ["다솜", 3, None, None, None])
    assert flat(beside) == [("가온유", 3, ""), ("다솜", 3, ""), ("나루", 4, "")]


def test_classes_written_once_for_many_children() -> None:
    lines: list[list[Any]] = [["반", "이름", "학년"], ["사랑", "가온유", 3], [None, "나루", 3], [None, "다솜", 3], ["소망", "가람", 4], [None, "솔봄", 4], [None, "한결", 4]]
    wanted = [("가온유", 3, "사랑반"), ("나루", 3, "사랑반"), ("다솜", 3, "사랑반"), ("가람", 4, "소망"), ("솔봄", 4, "소망"), ("한결", 4, "소망")]
    joined = read(*lines, merged=("A2:A4", "A5:A7"), rooms=("사랑반",))
    first_only = read(*lines, rooms=("사랑반",))
    assert flat(joined) == flat(first_only) == wanted
    assert joined[1].unsure == [] and first_only[1].unsure == ["class"]


@pytest.mark.parametrize(
    ("value", "grade", "room"),
    [("3학년 2반", 3, "3학년 2반"), ("3-2", 3, "3학년 2반"), (datetime(2026, 3, 2), 3, "3학년 2반"), ("초3 사랑반", 3, "사랑반"), ("3학년", 3, ""), ("중1", None, ""), ("유치부", None, "유치부")],
)
def test_grade_and_class_in_one_cell(value: Any, grade: int | None, room: str) -> None:
    [found, _] = read(["이름", "학년/반"], ["가온유", value], ["나루", "4학년 1반"])
    assert (found.grade, found.class_name) == (grade, room)
    [known, _] = read(["이름", "학년/반"], ["가온유", value], ["나루", "4학년 1반"], rooms=("3-2", "사랑반"))
    assert known.class_name == {"3학년 2반": "3-2"}.get(room, room)


def test_a_list_without_titles_is_read_by_the_look_of_its_values() -> None:
    found = read([1, "가온유", "초3", "2017-03-02", "010-0000-1001"], [2, "나루", "초4", "2016-03-02", 1000001002], [3, "Emma Virtual", "초4", "16.5.1", None])
    assert flat(found) == [("가온유", 3, ""), ("나루", 4, ""), ("Emma Virtual", 4, "")]
    assert found[1].details == {"birthday": "2016-03-02", "phone": "010-0000-1002"} and set(found[0].unsure) == {"name", "grade", "birthday", "phone"}


def test_the_grade_can_come_from_the_birthday() -> None:
    [found, _] = read(["이름", "생년월일"], ["가온유", 20170302], ["나루", "160302"])
    assert (found.grade, found.unsure) == (3, ["grade"]) and "생일로" in found.hints[0]


def test_a_child_on_two_sheets_is_one_child() -> None:
    everyone = ("전체", [["이름", "학년", "연락처"], ["가온유", 3, "010-0000-1001"], ["나루", 3, None], ["다솜", 4, None]], list[str]())
    love = ("사랑반", [["이름", "학년", "생일"], ["가온유", 3, "2017-03-02"], ["나루", 3, None]], list[str]())
    hope = ("소망반", [["이름", "학년", "생일"], ["나루", 3, None], ["다 솜", 4, None]], list[str]())
    pages = roster_book.read("a.xlsx", workbook(everyone, love, hope))
    found, _ = roster_table.students(pages, roster_table.guess(pages, []), [], TODAY.year)
    # 반이 다른 '나루'는 이름이 같은 다른 아이일 수 있어 합치지 않는다.
    assert flat(found) == [("가온유", 3, "사랑반"), ("나루", 3, "사랑반"), ("다솜", 4, "소망반"), ("나루", 3, "소망반")]
    assert found[0].details == {"phone": "010-0000-1001", "birthday": "2017-03-02"} and "합쳤습니다" in found[0].hints[0]


def test_phones_of_two_parents_and_mixed_cells() -> None:
    [one, *_] = read(["이름", "학년", "아버지 연락처", "어머니 연락처"], ["가온유", 3, "010-0000-1001", "010-0000-1002"], ["나루", 3, "010-0000-1003", "010-0000-1004"])
    assert one.details == {"phone": "010-0000-1001", "emergency_contacts": "어머니 010-0000-1002"}
    [two, *_] = read(["이름", "학년", "보호자"], ["가온유", 3, "모은정 (010-0000-1001)"], ["나루", 3, "구보람"])
    assert two.details == {"guardian": "모은정", "phone": "010-0000-1001"}
    [three, *_] = read(["이름", "학년", "연락처"], ["가온유", 3, "엄마 010-0000-1001 / 아빠 010-0000-1002"], ["나루", 3, "010-0000-1003"])
    assert three.details == {"phone": "010-0000-1001", "emergency_contacts": "아빠 010-0000-1002"}


def test_a_csv_from_korean_excel_is_read(world: World) -> None:
    admin = world.client()
    text = "이름,학년,생일\r\n가온유,3,2017-03-02\r\n나루,4,\r\n"
    for data in (text.encode("cp949"), text.encode("utf-8-sig"), text.replace(",", "\t").encode()):
        assert [(row["name"], row["grade"]) for row in preview(admin, data, name="명단.csv")["rows"]] == [("가온유", 3), ("나루", 4)]


def test_hidden_sheets_teachers_and_totals_are_not_students() -> None:
    def hide(book: Any) -> None:
        book["지난해"].sheet_state = "hidden"

    data = workbook(
        ("명단", [["이름", "학년"], ["가온유", 3], ["총 인원", 1], ["* 바뀐 내용은 담임에게 알려 주세요"]], []),
        ("교사 명단", [["이름", "연락처"], ["김담임", "010-0000-2001"]], []), ("지난해", [["이름", "학년"], ["나루", 3]], []), change=hide,
    )
    pages = roster_book.read("a.xlsx", data)
    found, left = roster_table.students(pages, roster_table.guess(pages, []), [], TODAY.year)
    assert [each.name for each in found] == ["가온유"] and [where for where, _ in left] == ["'명단' 시트 3번째 줄", "'명단' 시트 4번째 줄", "'교사 명단' 시트"]


def test_a_file_nobody_understands_can_be_read_by_hand(world: World) -> None:
    admin = world.client()
    data = workbook(("명단", [["1조/달리기", "가온유 어린이 (1)"], ["2조/줄넘기", "나루 어린이 (2)"]], []))
    found = preview(admin, data)
    assert found["rows"] == [] and [each["example"] for each in found["tables"][0]["columns"]] == ["1조/달리기", "가온유 어린이 (1)"]
    assert {"key": "name", "name": "이름"} in found["fields"]
    found["tables"][0]["columns"][1]["means"] = "name"
    again = preview(admin, data, found["tables"])
    assert [row["name"] for row in again["rows"]] == ["가온유 어린이 (1)", "나루 어린이 (2)"]


# 확인과 등록


def test_the_consent_date_is_still_required_and_can_be_filled_in(world: World) -> None:
    admin = world.client()
    found = preview(admin, workbook(("명단", [["이름", "학년", "반", "동의서"], ["가온유", 3, "사랑반", "O"], ["나루", 3, None, "X"]], [])))
    assert found["problems"] == 2 and all("동의서 날짜" in row["problems"][-1] for row in found["rows"])
    assert admin.post("/api/students/import", json={"rows": found["rows"]}).status_code == 422 and names(admin) == []
    rows = [{**row, "consent_signed_on": SIGNED} for row in found["rows"]]
    checked = ok(admin.post("/api/students/import/check", json={"rows": rows}))
    assert [row["problems"] for row in checked["rows"]] == [["'사랑반' 반이 없습니다. 반을 먼저 만들어 주세요."], []] and names(admin) == []
    assert [row["missing"] for row in (*found["rows"], *checked["rows"])] == [["class", "signed"], ["signed"], ["class"], []]
    ok(admin.post("/api/classes", json={"name": "사랑반"}))
    checked = ok(admin.post("/api/students/import/check", json={"rows": rows}))
    assert checked["problems"] == 0 and ok(admin.post("/api/students/import", json={"rows": checked["rows"]})) == {"added": 2}


def test_what_the_list_says_goes_into_the_child_document(world: World) -> None:
    admin = world.client()
    grade_field = ok(admin.post("/api/child-fields", json={"name": "학교", "kind": "text"}))["id"]
    header = ["이름", "학년", "동의서 날짜", "생일", "보호자", "연락처", "알레르기", "학교명", "첫 방문", "사는 곳"]
    lines = [
        header, ["가온유", 3, SIGNED, "2017.3.2", "모은정", 1000001001, "땅콩, 우유", "가상초", "2026-01-04", "푸른동"],
        ["나루", 3, SIGNED, "3/2", None, "02-000-1002", "없음", "-", None, None],
    ]
    data = workbook(("명단", lines, []))
    found = preview(admin, data)
    columns = found["tables"][0]["columns"]
    assert columns[7]["means"] == f"custom:{grade_field}" and columns[9]["means"] == "other"
    columns[9]["means"] = "new"
    found = preview(admin, data, found["tables"])
    first, second = found["rows"]
    assert first["details"] == {
        "birthday": "2017-03-02", "guardian": "모은정", "phone": "010-0000-1001", "allergies": "땅콩, 우유", f"custom:{grade_field}": "가상초",
        "first_visit": "2026-01-04", "new:사는 곳": "푸른동",
    }
    assert first["dropped"] == [] and [each["key"] for each in second["dropped"]] == ["birthday", "phone"] and second["problems"] == []
    assert "태어난 해" in second["dropped"][0]["text"] and "휴대폰 번호" in second["dropped"][1]["text"]
    assert ok(admin.post("/api/students/import", json={"rows": found["rows"]})) == {"added": 2}
    pages = [ok(admin.get(f"/api/children/{row['id']}")) for row in sorted(ok(admin.get("/api/students")), key=lambda row: str(row["name"]))]
    [new] = [field["id"] for field in pages[0]["custom_fields"] if field["name"] == "사는 곳"]
    one, two = (page["document"] for page in pages)
    assert one["basic"]["birthday"] == "2017-03-02" and one["basic"]["phone"] == "010-0000-1001" and one["safety"]["allergies"] == ["땅콩", "우유"]
    assert one["custom"] == {str(grade_field): "가상초", str(new): "푸른동"} and one["faith"]["first_visit"] == "2026-01-04"
    assert two["safety"]["allergies"] == [] and two["basic"]["birthday"] is None and two["basic"]["phone"] is None and two["custom"] == {}
    [history] = ok(admin.get(f"/api/children/{pages[0]['child']['id']}/history"))
    assert history["change"] == "엑셀 명단으로 등록"


def test_a_column_the_app_would_skip_is_offered_when_it_may_matter(world: World) -> None:
    """이름이 비슷한 칸과 건강 이야기가 적힌 비고는 넣되, 사람이 확인하도록 표시한다."""
    admin = world.client()
    field = ok(admin.post("/api/child-fields", json={"name": "다니는 학교", "kind": "text"}))["id"]
    lines = [["이름", "학년", "학교", "비고", "기타"], ["가온유", 3, "가상초", "땅콩 알레르기 있음", "회비 냄"], ["나루", 4, "가상초", "전학 예정", None]]
    found = preview(admin, workbook(("명단", lines, [])))
    assert [(column["means"], column["unsure"]) for column in found["tables"][0]["columns"][2:]] == [(f"custom:{field}", True), ("health_note", True), ("other", False)]
    assert found["rows"][0]["details"] == {f"custom:{field}": "가상초", "health_note": "땅콩 알레르기 있음"}
    assert set(found["rows"][0]["unsure"]) >= {f"custom:{field}", "health_note"}
    columns = found["tables"][0]["columns"]
    columns[3] |= {"means": "other", "unsure": False}
    assert "health_note" not in preview(admin, workbook(("명단", lines, [])), found["tables"])["rows"][0]["details"]


def test_a_changed_line_is_checked_again(world: World) -> None:
    admin, teacher = world.client(), world.client("park", "teacher")
    found = preview(admin, workbook(("명단", [["이름", "학년"], ["가온유(신입)", "유치부"]], [])))
    [row] = found["rows"]
    assert "name" in row["unsure"] and row["hints"] and row["problems"]
    row = {**row, "name": "가온유", "grade": 1, "consent_signed_on": SIGNED, "details": {"phone": "010 0000 1001", "custom:99": "값"}, "unsure": [], "hints": []}
    [again] = ok(admin.post("/api/students/import/check", json={"rows": [row]}))["rows"]
    assert again["problems"] == [] and again["details"]["phone"] == "010-0000-1001" and [each["key"] for each in again["dropped"]] == ["custom:99"]
    assert ok(admin.post("/api/students/import", json={"rows": [again]})) == {"added": 1}
    for path in ("check", "preview"):
        assert teacher.post(f"/api/students/import/{path}", json={"rows": [again]}).status_code == 403


def test_nothing_of_the_file_is_kept(world: World, caplog: pytest.LogCaptureFixture) -> None:
    world.ai_model = FakeModel(lambda _: CLASS_TABLES)
    admin = world.client()
    turn_on(admin)
    preview(admin, by_class())
    with world.pool.connection() as conn:
        uses = conn.execute("select row_to_json(u)::text as row from ai_uses u").fetchall()
        logs = conn.execute("select row_to_json(l)::text as row from audit.access_log l").fetchall()
    assert len(uses) == 1 and "가온유" not in str(uses) + str(logs) + caplog.text


def test_big_and_broken_files_are_refused(world: World) -> None:
    admin = world.client()
    many: list[list[Any]] = [["이름", "학년"], *([f"가온{chr(0xAC00 + n)}", 3] for n in range(501))]
    long: list[list[Any]] = [["이름", "학년"], *([[None, None]] * 1100), ["가온유", 3]]
    for data, name, words in (
        (workbook(("명단", many, [])), "a.xlsx", "500명"), (workbook(("명단", long, [])), "a.xlsx", "1,000줄"), (workbook(("명단", [], [])), "a.xlsx", "입력한 학생이 없습니다"),
        (b"\xd0\xcf\x11\xe0", "a.xls", "이전 형식"), (b"\xff\xfe\xff\x81", "a.csv", "글자를 읽을 수 없습니다"), (b"PK", "a.xlsx", "열 수 없습니다"),
    ):
        refused = admin.post("/api/students/import/preview", **upload(data, name))
        assert refused.status_code == 422 and words in refused.json()["detail"], words
    huge = Page("명단", [["이름"]])
    roster_book._spread(huge, ["A1:XFD1048576"])
    assert len(huge.lines) == 1 and len(huge.lines[0]) == roster_book.MAX_COLUMNS


def test_the_ai_form_is_a_part_of_the_table() -> None:
    """AI의 답이 앱의 표보다 넓은 뜻을 가질 수 없다."""
    seen: Given = [table(1, 0, 1, 1, "name")]
    assert roster_ai.Seen.model_validate({"tables": seen})
    for wrong in ("custom:1", "new", "가온유"):
        with pytest.raises(ValueError):
            roster_ai.Seen.model_validate({"tables": [table(1, 0, 1, 1, wrong)]})
