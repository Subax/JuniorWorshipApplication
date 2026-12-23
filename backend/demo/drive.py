"""구글 드라이브를 대신하는 폴더. 파일 이름은 '교사이름__사진이름.jpg'."""

from datetime import datetime
from pathlib import Path

from app.sources import KST, Listing, RemoteFolder, RemoteOther, RemotePhoto, SourceError


class DemoDrive:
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
