"""교사가 사진을 올리는 곳. 운영에서는 구글 드라이브의 공유 폴더 하나."""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import google.auth.transport.requests
import httpx
from google.oauth2 import service_account

from app.config import Settings
from app.forms import Refused

KST = ZoneInfo("Asia/Seoul")
FOLDER_TYPE = "application/vnd.google-apps.folder"
_ID = re.compile(r"[A-Za-z0-9_-]+")


class SourceError(Exception):
    """사진 저장소와 통신하지 못한 상태. 다음 주기에 다시 시도한다."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class RemoteFolder:
    id: str
    name: str
    link: str | None


@dataclass(frozen=True)
class RemotePhoto:
    id: str
    name: str
    link: str | None
    uploader_name: str
    uploader_email: str | None
    uploaded_at: datetime
    taken_at: datetime | None


@dataclass(frozen=True)
class RemoteOther:
    """사진이 아닌 파일. 갤러리에 넣지 않고 교사에게 알린다."""

    id: str
    name: str
    link: str | None


@dataclass
class Listing:
    folders: list[RemoteFolder] = field(default_factory=list)
    photos: list[RemotePhoto] = field(default_factory=list)
    others: list[RemoteOther] = field(default_factory=list)


class PhotoSource(Protocol):
    def list_folder(self, folder_id: str | None) -> Listing:
        """folder_id가 None이면 최상위 폴더."""

    def create_folder(self, name: str) -> RemoteFolder: ...

    def download(self, photo_id: str) -> bytes: ...


@dataclass(frozen=True)
class Entry:
    """행사 문서 폴더의 파일이나 폴더."""

    id: str
    name: str
    mime: str
    parent: str | None
    link: str | None
    modified_at: datetime
    editor: str | None = None
    size: int | None = None
    """구글 문서와 폴더는 크기가 없다."""

    @property
    def is_folder(self) -> bool:
        return self.mime == FOLDER_TYPE


class DocumentSource(Protocol):
    root_id: str
    """연결한 폴더. 이 폴더의 바깥은 열지 않는다."""

    def entry(self, entry_id: str) -> Entry | None:
        """없거나 볼 수 없는 파일이면 None."""

    def children(self, folder_ids: list[str]) -> list[Entry]: ...

    def create_folder(self, name: str) -> RemoteFolder: ...

    def download(self, photo_id: str) -> bytes: ...

    def part(self, entry_id: str, start: int, end: int) -> bytes:
        """파일의 한 구간. 끝 자리도 포함한다."""

    def export(self, entry_id: str, mime: str) -> bytes: ...


class GoogleDrive:
    """서비스 계정으로 접속한다. 교회 폴더 하나만 공유하므로 다른 파일은 볼 수 없다."""

    API = "https://www.googleapis.com/drive/v3/files"
    SCOPE = "https://www.googleapis.com/auth/drive"
    FIELDS = (
        "nextPageToken,files(id,name,mimeType,webViewLink,createdTime,"
        "owners(displayName,emailAddress),lastModifyingUser(displayName,emailAddress),"
        "imageMediaMetadata(time))"
    )

    ENTRY = "id,name,mimeType,parents,webViewLink,modifiedTime,lastModifyingUser(displayName),size,trashed"

    def __init__(self, http: httpx.Client, root_id: str) -> None:
        self._http = http
        self.root_id = root_id

    def list_folder(self, folder_id: str | None) -> Listing:
        listing = Listing()
        for file in self._files([folder_id or self.root_id], self.FIELDS):
            link = file.get("webViewLink")
            if file["mimeType"] == FOLDER_TYPE:
                listing.folders.append(RemoteFolder(file["id"], file["name"], link))
            elif file["mimeType"].startswith("image/"):
                listing.photos.append(_drive_photo(file))
            else:
                listing.others.append(RemoteOther(file["id"], file["name"], link))
        return listing

    def create_folder(self, name: str) -> RemoteFolder:
        body = {"name": name, "mimeType": FOLDER_TYPE, "parents": [self.root_id]}
        params = {"fields": "id,name,webViewLink", "supportsAllDrives": "true"}
        file = self._send("POST", self.API, params=params, json=body).json()
        return RemoteFolder(file["id"], file["name"], file.get("webViewLink"))

    def download(self, photo_id: str) -> bytes:
        params = {"alt": "media", "supportsAllDrives": "true"}
        return self._send("GET", f"{self.API}/{photo_id}", params=params).content

    def part(self, entry_id: str, start: int, end: int) -> bytes:
        # https://developers.google.com/workspace/drive/api/guides/manage-downloads#partial_download
        params = {"alt": "media", "supportsAllDrives": "true"}
        response = self._send("GET", f"{self.API}/{entry_id}", params=params, headers={"Range": f"bytes={start}-{end}"})
        # 구간을 무시하고 전체를 보내면 자리가 어긋나므로 필요한 만큼만 쓴다.
        return response.content if response.status_code == 206 else response.content[start : end + 1]

    def entry(self, entry_id: str) -> Entry | None:
        if not _ID.fullmatch(entry_id):
            return None
        params = {"fields": self.ENTRY, "supportsAllDrives": "true"}
        try:
            file = self._send("GET", f"{self.API}/{entry_id}", params=params).json()
        except SourceError as error:
            if error.status == 404:
                return None
            raise
        return None if file.get("trashed") else _drive_entry(file)

    def children(self, folder_ids: list[str]) -> list[Entry]:
        fields = f"nextPageToken,files({self.ENTRY})"
        batches = [folder_ids[start : start + 50] for start in range(0, len(folder_ids), 50)]
        return [_drive_entry(file) for batch in batches for file in self._files(batch, fields)]

    def export(self, entry_id: str, mime: str) -> bytes:
        """구글 문서를 다른 형식으로 받는다. https://developers.google.com/workspace/drive/api/reference/rest/v3/files/export"""
        try:
            return self._send("GET", f"{self.API}/{entry_id}/export", params={"mimeType": mime}).content
        except SourceError as error:
            if error.status == 403:
                raise Refused(
                    "구글이 이 문서를 변환하지 않았습니다. 변환 한도(10MB)를 넘은 문서일 수 있습니다. '구글 편집'으로 열어 주세요."
                ) from error
            raise

    def _files(self, folder_ids: list[str], fields: str) -> Iterator[dict[str, Any]]:
        inside = " or ".join(f"'{folder_id}' in parents" for folder_id in folder_ids)
        params = {
            "q": f"{inside if len(folder_ids) == 1 else f'({inside})'} and trashed = false",
            "fields": fields,
            "pageSize": "1000",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        while True:
            page = self._send("GET", self.API, params=params).json()
            yield from page["files"]
            if "nextPageToken" not in page:
                return
            params["pageToken"] = page["nextPageToken"]

    def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            response = self._http.request(method, url, **kwargs)
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            raise SourceError(f"구글 드라이브 응답 오류 {status}", status) from error
        except httpx.HTTPError as error:
            raise SourceError("구글 드라이브 연결 실패") from error
        return response


def _drive_photo(file: dict[str, Any]) -> RemotePhoto:
    # 공유 드라이브의 파일에는 소유자가 없어 마지막 수정자를 업로드한 사람으로 본다.
    owners = file.get("owners") or [file.get("lastModifyingUser", {})]
    email = owners[0].get("emailAddress")
    return RemotePhoto(
        id=file["id"],
        name=file["name"],
        link=file.get("webViewLink"),
        uploader_name=owners[0].get("displayName") or "알 수 없음",
        uploader_email=email.lower() if email else None,
        uploaded_at=datetime.fromisoformat(file["createdTime"]),
        taken_at=_camera_time(file.get("imageMediaMetadata", {}).get("time")),
    )


def _drive_entry(file: dict[str, Any]) -> Entry:
    return Entry(
        id=file["id"],
        name=file["name"],
        mime=file["mimeType"],
        parent=next(iter(file.get("parents", [])), None),
        link=file.get("webViewLink"),
        modified_at=datetime.fromisoformat(file["modifiedTime"]),
        editor=file.get("lastModifyingUser", {}).get("displayName"),
        size=int(file["size"]) if "size" in file else None,
    )


def _camera_time(raw: str | None) -> datetime | None:
    try:
        return datetime.strptime(raw or "", "%Y:%m:%d %H:%M:%S").replace(tzinfo=KST)
    except ValueError:
        return None


class _GoogleAuth(httpx.Auth):
    def __init__(self, credentials: service_account.Credentials) -> None:
        self._credentials = credentials

    def auth_flow(self, request: httpx.Request) -> Iterator[httpx.Request]:  # type: ignore[override]
        if not self._credentials.valid:
            try:
                self._credentials.refresh(google.auth.transport.requests.Request())  # type: ignore[no-untyped-call]
            except google.auth.exceptions.GoogleAuthError as error:
                raise SourceError("구글 계정 인증 실패") from error
        request.headers["Authorization"] = f"Bearer {self._credentials.token}"
        yield request


def open_google_drive(settings: Settings, root_id: str) -> GoogleDrive:
    if not settings.google_key_json and settings.google_key_file is None:
        raise SourceError("구글 서비스 계정의 키가 없습니다")
    try:
        text = settings.google_key_json or Path(str(settings.google_key_file)).read_text(encoding="utf-8")
        credentials = service_account.Credentials.from_service_account_info(  # type: ignore[no-untyped-call]
            json.loads(text), scopes=[GoogleDrive.SCOPE]
        )
    except (OSError, ValueError) as error:
        raise SourceError("구글 서비스 계정의 키를 읽을 수 없습니다") from error
    return GoogleDrive(httpx.Client(auth=_GoogleAuth(credentials), timeout=60), root_id)


def open_event_drive(settings: Settings) -> DocumentSource | None:
    """행사 문서 폴더. 사진 폴더와 따로 공유해서 서로 섞이지 않게 한다."""
    if settings.photo_source == "google" and settings.google_event_folder_id:
        return open_google_drive(settings, settings.google_event_folder_id)
    if settings.photo_source == "demo":
        from demo.drive import DemoDocuments

        root = settings.demo_drive_dir.with_name("demo-events")
        root.mkdir(parents=True, exist_ok=True)
        return DemoDocuments(root)
    return None


def open_source(settings: Settings) -> PhotoSource | None:
    if settings.photo_source == "google":
        return open_google_drive(settings, settings.google_folder_id)
    if settings.photo_source == "demo":
        from demo.drive import DemoDrive

        return DemoDrive(settings.demo_drive_dir)
    return None
