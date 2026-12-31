"""앱 안에서 여는 구글 드라이브. 연결한 행사 문서 폴더 안의 파일만 읽는다."""

import hashlib
import io
import os
import re
import tempfile
import time
import unicodedata
import zipfile
from collections.abc import Callable, Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from openpyxl import load_workbook

from app.forms import Refused
from app.images import UnreadableImage, decode
from app.sources import DocumentSource, Entry

GOOGLE = "application/vnd.google-apps."
SHEET = GOOGLE + "spreadsheet"
PDF = "application/pdf"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# https://developers.google.com/workspace/drive/api/guides/ref-export-formats
EXPORTS = {GOOGLE + "document": PDF, GOOGLE + "presentation": PDF, GOOGLE + "drawing": PDF, SHEET: XLSX}
PICTURES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
"""브라우저가 바로 여는 사진. SVG는 스크립트를 담을 수 있어 내려받기만 제공한다."""
HEIC = {"image/heic", "image/heif"}

MAX_FILE = 50 * 1024 * 1024
MAX_UNZIPPED = 100 * 1024 * 1024
MAX_ROWS, MAX_COLUMNS, MAX_SHEETS = 300, 40, 20
MAX_DEPTH = 10

PART = 4 * 1024 * 1024
"""동영상을 한 번에 보내는 크기. 화면이 보는 만큼씩 이어서 요청하므로 큰 파일도 바로 재생된다."""

View = Literal["pdf", "table", "image", "video", "download", "link"]


class NotShared(Exception):
    """연결한 폴더 안에 없는 파일. 바깥에 있는지, 아예 없는지는 구분해서 알려 주지 않는다."""


def view_of(entry: Entry) -> View:
    if entry.mime == SHEET:
        return "table"
    if entry.mime == PDF or entry.mime in EXPORTS:
        return "pdf"
    if entry.mime in PICTURES | HEIC:
        return "image"
    if entry.mime.startswith("video/"):
        return "video"
    # 설문지, 바로가기처럼 내려받을 수 없는 구글 파일은 구글에서만 연다.
    return "link" if entry.mime.startswith(GOOGLE) else "download"


def trail(source: DocumentSource, entry_id: str) -> list[Entry]:
    """연결한 폴더 바로 아래부터 그 파일까지. 위로 올라가다 연결한 폴더를 만나지 못하면 NotShared."""
    found: list[Entry] = []
    while entry_id != source.root_id:
        entry = source.entry(entry_id) if len(found) < MAX_DEPTH else None
        if entry is None or entry.parent is None:
            raise NotShared
        found.append(entry)
        entry_id = entry.parent
    return found[::-1]


def find(source: DocumentSource, entry_id: str) -> Entry:
    path = trail(source, entry_id)
    if not path or path[-1].is_folder:
        raise NotShared
    return path[-1]


def walk(source: DocumentSource) -> Iterator[tuple[Entry, str | None]]:
    """모든 파일과 들어 있는 폴더의 이름."""
    folders: dict[str, str | None] = {source.root_id: None}
    level = [source.root_id]
    for _ in range(MAX_DEPTH):
        if not level:
            return
        inside, level = source.children(level), []
        for entry in inside:
            if entry.is_folder and entry.id not in folders:
                folders[entry.id] = entry.name
                level.append(entry.id)
            elif not entry.is_folder:
                yield entry, folders.get(entry.parent or "")


def search(source: DocumentSource, text: str) -> list[tuple[Entry, str | None]]:
    """구글의 이름 검색은 앞부분이 같은 이름만 찾으므로, 목록을 받아 직접 찾는다."""
    words = _plain(text).split()
    return newest([found for found in walk(source) if all(word in _plain(found[0].name) for word in words)])


def newest(found: list[tuple[Entry, str | None]]) -> list[tuple[Entry, str | None]]:
    return sorted(found, key=lambda each: each[0].modified_at, reverse=True)


def _plain(text: str) -> str:
    # 맥에서 올린 파일 이름은 한글 자모가 분리되어 있을 수 있다.
    return unicodedata.normalize("NFC", text).lower()


class Shelf:
    """받은 파일을 맥미니에 잠깐 보관한다. 파일을 고치면 수정 시각이 달라져 새로 받는다."""

    KEEP_SECONDS = 86400
    MAX_BYTES = 500 * 1024 * 1024

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def get(self, entry: Entry, load: Callable[[], bytes]) -> bytes:
        key = hashlib.sha256(f"{entry.id}\n{entry.modified_at.isoformat()}".encode()).hexdigest()
        path = self._folder / key
        self._tidy()
        try:
            return path.read_bytes()
        except OSError:
            data = load()
        self._folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self._folder, delete=False) as partial:
            partial.write(data)
        os.replace(partial.name, path)
        return data

    def _tidy(self) -> None:
        """오래된 파일과, 한도를 넘으면 먼저 받은 파일부터 지운다."""
        left = self.MAX_BYTES
        for path, stat in sorted(self._files(), key=lambda each: -each[1].st_mtime):
            left -= stat.st_size
            if left < 0 or stat.st_mtime < time.time() - self.KEEP_SECONDS:
                path.unlink(missing_ok=True)

    def _files(self) -> Iterator[tuple[Path, os.stat_result]]:
        for path in self._folder.glob("*"):
            try:
                yield path, path.stat()
            except OSError:
                continue


def read(source: DocumentSource, shelf: Shelf, entry: Entry) -> tuple[bytes, str]:
    """(내용, 형식). 구글 문서는 PDF로, 시트는 엑셀로 받는다."""
    if view_of(entry) == "link":
        raise Refused("앱에서 열 수 없는 파일입니다. '구글 편집'으로 열어 주세요.")
    if (entry.size or 0) > MAX_FILE:
        raise Refused("50MB보다 큰 파일은 앱에서 열 수 없습니다. '구글 편집'으로 열어 주세요.")
    if exported := EXPORTS.get(entry.mime):
        return shelf.get(entry, lambda: source.export(entry.id, exported)), exported
    return shelf.get(entry, lambda: source.download(entry.id)), entry.mime


def stretch(asked: str | None, size: int) -> tuple[int, int] | None:
    """Range 요청이 가리키는 처음과 끝 자리. 없거나 여러 구간이면 None(전체). 파일을 벗어나면 ValueError."""
    found = re.fullmatch(r"bytes=(\d*)-(\d*)", (asked or "").strip())
    if not found or found.groups() == ("", ""):
        return None
    first, last = found.groups()
    start = int(first) if first else max(size - int(last), 0)
    end = min(int(last), size - 1) if first and last else size - 1
    if start >= size or end < start:
        raise ValueError(asked)
    return start, min(end, start + PART - 1)


def parts(source: DocumentSource, entry: Entry, size: int) -> Iterator[bytes]:
    """처음부터 끝까지. 큰 동영상도 메모리에 한 번에 올리지 않는다."""
    for start in range(0, size, PART):
        yield source.part(entry.id, start, min(start + PART, size) - 1)


def picture(data: bytes, mime: str) -> tuple[bytes, str]:
    """아이폰의 HEIC 사진은 모든 브라우저가 여는 JPEG로 바꾼다."""
    if mime not in HEIC:
        return data, mime
    try:
        image = decode(data)
    except UnreadableImage:
        raise Refused("사진 파일을 열 수 없습니다.") from None
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue(), "image/jpeg"


def tables(data: bytes) -> list[dict[str, Any]]:
    """시트마다 화면에 보이는 값. 수식 대신 계산된 값을 읽는다."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(file.file_size for file in archive.infolist()) > MAX_UNZIPPED:
                raise Refused("표가 너무 큽니다. '구글 편집'으로 열어 주세요.")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        return [_table(sheet) for sheet in book.worksheets[:MAX_SHEETS] if sheet.sheet_state == "visible"]
    except (OSError, KeyError, ValueError, IndexError, TypeError, zipfile.BadZipFile):
        raise Refused("표를 읽을 수 없습니다. '구글 편집'으로 열어 주세요.") from None


def _table(sheet: Any) -> dict[str, Any]:
    sheet.reset_dimensions()  # 파일에 적힌 크기가 실제와 다를 수 있다.
    rows = [[_shown(cell) for cell in row] for row in sheet.iter_rows(max_row=MAX_ROWS + 1, max_col=MAX_COLUMNS + 1)]
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((place + 1 for row in rows for place, text in enumerate(row) if text), default=0)
    kept = min(width, MAX_COLUMNS)
    return {
        "name": sheet.title,
        "rows": [(row + [""] * kept)[:kept] for row in rows[:MAX_ROWS]],
        "cut": len(rows) > MAX_ROWS or width > MAX_COLUMNS,
    }


def _shown(cell: Any) -> str:
    value, style = cell.value, str(getattr(cell, "number_format", ""))
    if value is None:
        return ""
    if isinstance(value, bool):
        return "예" if value else "아니요"
    if isinstance(value, datetime):
        return f"{value:%Y-%m-%d}" if value.time() == datetime.min.time() else f"{value:%Y-%m-%d %H:%M}"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, int | float):
        if "%" in style:
            return f"{value * 100:.10g}%"
        number = round(value, 10)
        whole = int(number) if number == int(number) else number
        return f"{whole:,}" if "#,##0" in style else str(whole)
    return str(value)
