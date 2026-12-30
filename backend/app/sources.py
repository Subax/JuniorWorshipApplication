"""교사가 사진을 올리는 곳. 운영에서는 구글 드라이브의 공유 폴더 하나."""

import json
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

KST = ZoneInfo("Asia/Seoul")
FOLDER_TYPE = "application/vnd.google-apps.folder"


class SourceError(Exception):
    """사진 저장소와 통신하지 못한 상태. 다음 주기에 다시 시도한다."""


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


class GoogleDrive:
    """서비스 계정으로 접속한다. 교회 폴더 하나만 공유하므로 다른 파일은 볼 수 없다."""

    API = "https://www.googleapis.com/drive/v3/files"
    SCOPE = "https://www.googleapis.com/auth/drive"
    FIELDS = (
        "nextPageToken,files(id,name,mimeType,webViewLink,createdTime,"
        "owners(displayName,emailAddress),lastModifyingUser(displayName,emailAddress),"
        "imageMediaMetadata(time))"
    )

    def __init__(self, http: httpx.Client, root_id: str) -> None:
        self._http = http
        self._root_id = root_id

    def list_folder(self, folder_id: str | None) -> Listing:
        listing = Listing()
        for file in self._files(folder_id or self._root_id):
            link = file.get("webViewLink")
            if file["mimeType"] == FOLDER_TYPE:
                listing.folders.append(RemoteFolder(file["id"], file["name"], link))
            elif file["mimeType"].startswith("image/"):
                listing.photos.append(_drive_photo(file))
            else:
                listing.others.append(RemoteOther(file["id"], file["name"], link))
        return listing

    def create_folder(self, name: str) -> RemoteFolder:
        body = {"name": name, "mimeType": FOLDER_TYPE, "parents": [self._root_id]}
        params = {"fields": "id,name,webViewLink", "supportsAllDrives": "true"}
        file = self._send("POST", self.API, params=params, json=body).json()
        return RemoteFolder(file["id"], file["name"], file.get("webViewLink"))

    def download(self, photo_id: str) -> bytes:
        params = {"alt": "media", "supportsAllDrives": "true"}
        return self._send("GET", f"{self.API}/{photo_id}", params=params).content

    def _files(self, folder_id: str) -> Iterator[dict[str, Any]]:
        params = {
            "q": f"'{folder_id}' in parents and trashed = false",
            "fields": self.FIELDS,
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
            raise SourceError(f"구글 드라이브 응답 오류 {error.response.status_code}") from error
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
        raise SourceError("구글 서비스 계정의 열쇠가 없습니다")
    try:
        text = settings.google_key_json or Path(str(settings.google_key_file)).read_text(encoding="utf-8")
        credentials = service_account.Credentials.from_service_account_info(  # type: ignore[no-untyped-call]
            json.loads(text), scopes=[GoogleDrive.SCOPE]
        )
    except (OSError, ValueError) as error:
        raise SourceError("구글 서비스 계정의 열쇠를 읽을 수 없습니다") from error
    return GoogleDrive(httpx.Client(auth=_GoogleAuth(credentials), timeout=60), root_id)


def open_event_drive(settings: Settings) -> PhotoSource | None:
    """행사 문서 폴더. 사진 폴더와 따로 공유해서 서로 섞이지 않게 한다."""
    if settings.photo_source == "google" and settings.google_event_folder_id:
        return open_google_drive(settings, settings.google_event_folder_id)
    if settings.photo_source == "demo":
        from demo.drive import DemoDrive

        root = settings.demo_drive_dir.with_name("demo-events")
        root.mkdir(parents=True, exist_ok=True)
        return DemoDrive(root)
    return None


def open_source(settings: Settings) -> PhotoSource | None:
    if settings.photo_source == "google":
        return open_google_drive(settings, settings.google_folder_id)
    if settings.photo_source == "demo":
        from demo.drive import DemoDrive

        return DemoDrive(settings.demo_drive_dir)
    return None
