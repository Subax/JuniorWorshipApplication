"""구글 드라이브를 대신하는 폴더."""

import mimetypes
from datetime import datetime
from pathlib import Path

from app.documents import EXPORTS, GOOGLE, PDF, SHEET
from app.sources import FOLDER_TYPE, KST, Entry, Listing, RemoteFolder, RemoteOther, RemotePhoto, SourceError


class DemoDrive:
    """활동 사진 폴더. 파일 이름은 '교사이름__사진이름.jpg'."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def list_folder(self, folder_id: str | None) -> Listing:
        listing = Listing()
        base = self._root / (folder_id or "")
        for path in sorted(base.iterdir()):
            file_id = str(path.relative_to(self._root))
            if path.is_dir():
                listing.folders.append(RemoteFolder(file_id, path.name, "https://drive.google.com/"))
            elif path.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic"):
                teacher, _, name = path.name.rpartition("__")
                saved = datetime.fromtimestamp(path.stat().st_mtime, KST)
                listing.photos.append(RemotePhoto(file_id, name, "https://drive.google.com/", teacher or "알 수 없음", None, saved, None))
            else:
                listing.others.append(RemoteOther(file_id, path.name, "https://drive.google.com/"))
        return listing

    def create_folder(self, name: str) -> RemoteFolder:
        (self._root / name).mkdir(parents=True, exist_ok=True)
        return RemoteFolder(name, name, "https://drive.google.com/")

    def download(self, photo_id: str) -> bytes:
        try:
            return (self._root / photo_id).read_bytes()
        except OSError as error:
            raise SourceError("데모 사진을 읽을 수 없음") from error


class DemoDocuments:
    """행사 문서 폴더. 구글 문서는 .gdoc과 .gslides(내용은 PDF), 시트는 .gsheet(내용은 엑셀) 파일로 대신한다."""

    KINDS = {".gdoc": GOOGLE + "document", ".gslides": GOOGLE + "presentation", ".gsheet": SHEET, ".pdf": PDF}
    root_id = "."

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def entry(self, entry_id: str) -> Entry | None:
        path = self._path(entry_id)
        return self._entry(path) if path else None

    def children(self, folder_ids: list[str]) -> list[Entry]:
        folders = [path for folder_id in folder_ids if (path := self._path(folder_id)) and path.is_dir()]
        inside = [path for folder in folders for path in sorted(folder.iterdir()) if not path.name.startswith(".")]
        return [self._entry(path) for path in inside if self._path(str(path))]

    def create_folder(self, name: str) -> RemoteFolder:
        (self._root / name).mkdir(parents=True, exist_ok=True)
        return RemoteFolder(name, name, "https://drive.google.com/")

    def download(self, photo_id: str) -> bytes:
        path = self._path(photo_id)
        if path is None or not path.is_file():
            raise SourceError("데모 문서를 읽을 수 없음")
        return path.read_bytes()

    def part(self, entry_id: str, start: int, end: int) -> bytes:
        return self.download(entry_id)[start : end + 1]

    def export(self, entry_id: str, mime: str) -> bytes:
        return self.download(entry_id)

    def _path(self, entry_id: str) -> Path | None:
        """폴더 밖을 가리키는 번호는 없는 파일로 본다."""
        try:
            path = (self._root / entry_id).resolve()
            return path if path.is_relative_to(self._root) and path.exists() else None
        except (OSError, ValueError):
            return None

    def _entry(self, path: Path) -> Entry:
        kind = path.suffix.lower()
        mime = FOLDER_TYPE if path.is_dir() else self.KINDS.get(kind) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        stat = path.stat()
        return Entry(
            id=str(path.relative_to(self._root)),
            name=path.stem if mime in EXPORTS else path.name,
            mime=mime,
            parent=str(path.parent.relative_to(self._root)),
            link="https://drive.google.com/",
            modified_at=datetime.fromtimestamp(stat.st_mtime, KST),
            editor="이가상",
            size=None if mime == FOLDER_TYPE or mime in EXPORTS else stat.st_size,
        )
