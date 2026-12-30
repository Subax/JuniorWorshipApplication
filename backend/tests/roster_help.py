"""시험용 가상 명단. 이름과 연락처는 모두 지어낸 것이다."""

import io
import json
from collections.abc import Callable
from datetime import date
from typing import Any

from openpyxl import Workbook
from openpyxl.comments import Comment

Sheet = tuple[str, list[list[Any]], list[str]]
"""시트 이름, 줄, 합친 칸."""

TITLES = ["번호", "성  명", "학년", "생년월일", "보호자", None, "특이사항"]
UNDER = [None, None, None, None, "성함", "연락처", None]


def workbook(*sheets: Sheet, change: Callable[[Workbook], None] | None = None) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for title, lines, merged in sheets:
        page = book.create_sheet(title)
        for line in lines:
            page.append(line)
        for area in merged:
            page.merge_cells(area)
    if change:
        change(book)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def by_class() -> bytes:
    """반마다 시트가 나뉘고, 위에 큰 제목이 있고, 칸 제목이 두 줄로 합쳐진 명단."""

    def sheet(room: str, grade: int, teacher: str, *children: tuple[str, date, str, str, str | None]) -> Sheet:
        lines: list[list[Any]] = [[f"2026년 {grade}학년 {room} 명단 (담임: {teacher})"], [], TITLES, UNDER]
        lines += [[number, name, f"초{grade}", born, guardian, phone, note] for number, (name, born, guardian, phone, note) in enumerate(children, start=1)]
        lines += [[], ["합계", len(children)]]
        return room, lines, ["A1:G1", "A3:A4", "B3:B4", "C3:C4", "D3:D4", "E3:F3", "G3:G4"]

    def comment(book: Workbook) -> None:
        book.worksheets[0]["B5"].comment = Comment("윤메모 어머니 010-0000-9999", "최작성")
        book.worksheets[0].oddHeader.center.text = "문머리"

    return workbook(
        sheet("사랑반", 3, "김담임", ("가온유", date(2017, 3, 2), "모은정", "010-0000-1001", None), ("나 루", date(2017, 5, 4), "구보람", "010-0000-1002", "땅콩 못 먹음"),
              ("남궁가람", date(2017, 7, 1), "남궁석", "010-0000-1003", None)),
        sheet("소망반", 4, "이담임", ("Emma Virtual", date(2016, 2, 1), "John Virtual", "010-0000-1004", "귤"), ("다솜이나", date(2016, 9, 9), "", "010-0000-1005", None)),
        change=comment,
    )


SECRETS = (
    "가온유", "온유", "나 루", "나루", "남궁가람", "남궁", "가람", "Emma", "Virtual", "John", "다솜이나", "다솜", "모은정", "은정", "구보람", "보람", "남궁석", "김담임", "이담임",
    "윤메모", "최작성", "문머리", "사랑", "소망", "땅콩", "귤", "1001", "1002", "1003", "1004", "1005", "9999", "010", "2017", "2016", "2026",
)


def upload(data: bytes, name: str = "가온유 명단.xlsx", tables: Any = None) -> dict[str, Any]:
    sent: dict[str, Any] = {"files": {"file": (name, data, "application/octet-stream")}}
    if tables is not None:
        sent["data"] = {"tables": json.dumps([_chosen(table) for table in tables])}
    return sent


def _chosen(table: dict[str, Any]) -> dict[str, Any]:
    """화면이 고친 표를 다시 보낼 때처럼, 보여 주기만 하는 칸은 뺀다."""
    columns = [{key: column[key] for key in ("at", "means", "unsure")} for column in table["columns"]]
    return {**{key: value for key, value in table.items() if key != "sheet_name"}, "columns": columns}


def column(at: int, means: str, unsure: bool = False) -> dict[str, Any]:
    return {"at": at, "means": means, "unsure": unsure}


def table(sheet: int, header: int, first: int, last: int, *means: str, **more: Any) -> dict[str, Any]:
    return {
        "sheet": sheet, "header": header, "first": first, "last": last, "label": 0, "class_from": "none", "grade_from": "none",
        "columns": [column(at, each) for at, each in enumerate(means, start=1)], **more,
    }
