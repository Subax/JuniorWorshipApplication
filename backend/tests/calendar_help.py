"""2027 연간 계획안의 표를 원본 그림의 칸 그대로 옮긴 것. 붙여 넣기, 엑셀, 가짜 AI의 답이 모두 이 표에서 나온다."""

import csv
import io
import json
from typing import Any

from openpyxl import Workbook

from app.config import BACKEND

ANSWER = json.loads((BACKEND / "plans" / "2027.json").read_text(encoding="utf-8"))
TITLE = "2027 주니어워십 연간 계획안"
HEADER = ["월", "일", "교회력", "교육활동", "연중행사"]
MONTHS: dict[int, tuple[list[tuple[int, str, str]], list[str]]] = {
    1: (
        [(3, "신년주일", "신입생 환영 / 생일 축하"), (10, "", "Come and See Worship 1"), (17, "", ""), (24, "", ""), (31, "", "")],
        ["신입생 환영회 및 교사 소개", "생일 축하", "공과 모임(학년별/반별 공과)", "기획팀 M.T.(1/8-9) 예정", "Come and See Worship 1"],
    ),
    2: (
        [(7, "설날", "명절 프로그램 / 생일 축하"), (14, "", "Come and See Worship 2"), (21, "", "드림 페스티벌 1 / 키즈워십"), (28, "", "")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "기획팀 M.T.(2/5-6) 예정", "설 연휴(2/7-9)", "Come and See Worship 2", "드림 페스티벌 1(키즈워십)"],
    ),
    3: (
        [(7, "", "생일 축하"), (14, "창립기념주일", "Come and See Worship 3"), (21, "종려주일", "고난주간 프로그램"), (28, "부활주일", "부활절 프로그램")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "Come and See Worship 3", "고난주간, 부활절 프로그램", "교사 세미나(추가 예정)"],
    ),
    4: (
        [(4, "", "생일 축하"), (11, "", "Come and See Worship 4"), (18, "", ""), (25, "", "")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "Come and See Worship 4"],
    ),
    5: (
        [(2, "어린이주일", "드림 페스티벌 2 / 히즈쇼"), (9, "어버이주일", "Come and See Worship 5"), (16, "스승의주일", "근속교사 시상 / 생일 축하"),
         (23, "", ""), (30, "", "")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "드림 페스티벌 2(히즈쇼)", "Come and See Worship 5", "근속교사 시상"],
    ),
    6: (
        [(6, "", "생일 축하"), (13, "", "Come and See Worship 6"), (20, "", ""), (27, "", "드림 페스티벌 3 / 주니어워십")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "Come and See Worship 6", "드림 페스티벌 3(주니어워십)"],
    ),
    7: (
        [(4, "", "생일 축하"), (11, "", "주드림 1"), (18, "", ""), (25, "", "드림 페스티벌 4 / 베이비워십")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "주드림 1", "드림 페스티벌 4(베이비워십)"],
    ),
    8: (
        [(8, "", "* 고학년 여름 수련회(8/8-10)\n/ 생일 축하"), (15, "", "* 저학년 원데이 캠프(8/14)"), (22, "", ""), (29, "", "")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "고학년 여름 수련회(8/8-10)", "저학년 원데이 캠프(8/14)"],
    ),
    9: (
        [(5, "", "주드림 2 / 생일 축하"), (12, "추석", "명절 프로그램"), (19, "", "드림 페스티벌 5 / 키즈워십"), (26, "", "")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "주드림 2", "드림 페스티벌 5(키즈워십)", "전체 교사 M.T.(9/24-25) 예정"],
    ),
    10: (
        [(3, "", "생일 축하"), (10, "", "인성 교육 1"), (17, "", ""), (24, "", ""), (31, "", "")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "인성 교육 1", "전체 교사 M.T.(10/1-2) 예정", "전체 교사 M.T.(10/8-9) 예정"],
    ),
    11: (
        [(7, "", "주드림 3 / 생일 축하"), (14, "", "달란트 축제"), (21, "추수감사주일", "추수감사절 프로그램"), (28, "", "드림 페스티벌 6 / 주니어워십")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "주드림 3", "달란트 축제", "추수감사절 프로그램", "드림 페스티벌 6(주니어워십)", "대림절 프로그램(예정)"],
    ),
    12: (
        [(5, "", "생일 축하"), (12, "", "인성 교육 2"), (19, "성탄주일", "드림 페스티벌 7 / 베이비워십"), (26, "", "졸업 예배")],
        ["생일 축하", "공과 모임(학년별/반별 공과)", "인성 교육 2", "드림 페스티벌 7(베이비워십)", "대림절 프로그램(예정)", "성탄주일", "졸업 예배"],
    ),
}

Shape = tuple[str, str, str, str, bool, bool, str]
"""(제목, 종류, 시작일, 끝일, 날짜가 있는지, 예정, 메모)"""


def lines() -> list[list[str]]:
    """합쳐진 '월'과 '연중행사' 칸은 첫 줄에만 글이 있다."""
    found = [[TITLE], HEADER]
    for month, (days, whole) in MONTHS.items():
        for at, (day, season, program) in enumerate(days):
            listed = "\n".join(f"{number}) {text}" for number, text in enumerate(whole, start=1))
            found.append([str(month) if at == 0 else "", str(day), season, program, listed if at == 0 else ""])
    return found


def pasted(rows: list[list[str]] | None = None) -> str:
    """엑셀이나 한글에서 표를 복사했을 때의 글."""
    out = io.StringIO()
    csv.writer(out, delimiter="\t", lineterminator="\n").writerows(rows or lines())
    return out.getvalue()


def workbook() -> bytes:
    book = Workbook()
    book.active.title = "안내"
    sheet = book.create_sheet("계획")
    for row in lines():
        sheet.append([int(cell) if cell.isdecimal() else cell or None for cell in row])
    top = 3
    for days, _ in MONTHS.values():
        for column in (1, 5):
            sheet.merge_cells(start_row=top, end_row=top + len(days) - 1, start_column=column, end_column=column)
        top += len(days)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def scanned(**changes: Any) -> dict[str, Any]:
    """그림을 읽은 AI의 답. 빈 줄은 빼고, '월'은 모든 줄에 쓴다."""
    month, rows = "", []
    for row in lines()[2:]:
        month = row[0] or month
        if any(row[2:]):
            rows.append({"cells": [month, *row[1:]], "unsure": False})
    return {"title": TITLE, "columns": HEADER, "rows": rows} | changes


def answer() -> set[Shape]:
    """backend/plans/2027.json의 모든 일정."""
    return {
        (each["title"], each["kind"], each["starts_on"], each["ends_on"], True, each["tentative"], each.get("note", "")) for each in ANSWER["items"]
    } | {(each["title"], each["kind"], f"{each['month']}-01", f"{each['month']}-01", False, True, "") for each in ANSWER["undated"]}


def shapes(items: list[dict[str, Any]]) -> set[Shape]:
    return {
        (each["title"], each["kind"], each["starts_on"], each["ends_on"], each["dated"], each["tentative"], each["note"]) for each in items
    }
