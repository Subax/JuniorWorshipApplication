"""내려받는 엑셀 파일의 마무리."""

import io
from collections.abc import Iterable

from openpyxl import Workbook
from openpyxl.styles import Font


def finish(book: Workbook, bold: Iterable[int]) -> bytes:
    page = book.active
    for number in bold:
        for cell in page[number]:
            cell.font = Font(bold=True)
    for line in page.iter_rows():
        for cell in line:
            if cell.data_type == "f":
                cell.data_type = "s"  # 사람이 적은 글이 '='로 시작해도 계산식으로 읽지 않는다.
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
