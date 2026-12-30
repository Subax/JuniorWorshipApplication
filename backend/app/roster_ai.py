"""양식과 다른 명단을 AI가 읽는 방법을 정한다. AI는 roster_shape가 만든 표의 모양만 보고 줄과 칸의 번호로 답하며, 값은 앱이 이 컴퓨터에서 읽는다."""

from typing import Annotated, Literal

from pydantic import Field

from app import ai, roster_shape, roster_table
from app.forms import BadValue, Form, Refused
from app.roster_book import Page
from app.roster_table import Column, Core, Detail, From, Table

How = Literal["form", "ai", "rules", "person"]


class SeenColumn(Form):
    at: Annotated[int, Field(ge=1)]
    means: Literal[Core, Detail, "other"]
    unsure: bool


class SeenTable(Form):
    sheet: Annotated[int, Field(ge=1)]
    header: Annotated[int, Field(ge=0)]
    first: Annotated[int, Field(ge=1)]
    last: Annotated[int, Field(ge=1)]
    label: Annotated[int, Field(ge=0)]
    class_from: From
    grade_from: From
    columns: Annotated[list[SeenColumn], Field(max_length=40)]


class Seen(Form):
    tables: Annotated[list[SeenTable], Field(max_length=60)]


def ask(desk: ai.Desk, pages: list[Page]) -> list[Table]:
    materials = [ai.Material(f"시트 {number}", text) for number, text in enumerate(roster_shape.describe(pages), start=1)]
    found = ai.ask(desk, "roster_table", materials, Seen).value.tables
    return roster_table.sound(pages, [_table(pages, Table.model_validate(each.model_dump())) for each in found])


def _table(pages: list[Page], table: Table) -> Table:
    """AI의 답을 칸 제목, 값과 비교한다. 서로 다르면 확신이 낮은 것으로 표시한다."""
    if table.sheet > len(pages):
        raise BadValue("AI가 파일에 없는 시트로 답했습니다.")
    page = pages[table.sheet - 1]
    columns = []
    for column in table.columns:
        titled = roster_table.means_of(roster_table.title_of(page, table, column.at))
        if column.means == "other" and titled not in (None, "other") and not table.at(titled):
            tried = Column(at=column.at, means=titled, unsure=True)
            columns.append(tried if roster_table.fits(page, table, tried) else Column(at=column.at))
        else:
            wrong = not roster_table.fits(page, table, column) or titled not in (None, column.means)
            columns.append(Column(at=column.at, means=column.means, unsure=column.means != "other" and (column.unsure or wrong)))
    return table.model_copy(update={"columns": columns})


def find(desk: ai.Desk, pages: list[Page], rooms: list[str]) -> tuple[list[Table], How, str | None]:
    """(읽을 표, 찾은 방법, AI를 쓰지 못한 이유). AI를 쓸 수 없거나 답이 맞지 않으면 앱의 규칙으로 찾는다."""
    reason = desk.problem
    if reason is None:
        try:
            tables = ask(desk, pages)
            if any(table.at("name") for table in tables):
                return tables, "ai", None
            reason = "AI가 이 파일에서 학생 명단을 찾지 못했습니다."
        except BadValue:
            reason = "AI가 찾은 칸이 파일과 맞지 않았습니다."
        except Refused as refused:
            reason = str(refused)
    return roster_table.guess(pages, rooms) or roster_table.blank(pages), "rules", reason
