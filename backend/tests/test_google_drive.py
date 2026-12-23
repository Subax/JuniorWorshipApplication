import httpx
import pytest

from app.sources import GoogleDrive, SourceError


def drive(handler) -> GoogleDrive:
    return GoogleDrive(httpx.Client(transport=httpx.MockTransport(handler)), "root")


def test_reads_every_page_and_sorts_file_kinds() -> None:
    folder = {"id": "f1", "name": "261220", "mimeType": "application/vnd.google-apps.folder", "createdTime": "2026-12-20T03:00:00Z"}
    photo = {
        "id": "p1", "name": "IMG_1.HEIC", "mimeType": "image/heif", "webViewLink": "https://x/p1",
        "createdTime": "2026-12-20T03:00:00.000Z",
        "owners": [{"displayName": "김교사", "emailAddress": "Teacher@Example.com"}],
        "imageMediaMetadata": {"time": "2026:12:20 11:30:00"},
    }
    video = {"id": "v1", "name": "a.mp4", "mimeType": "video/mp4", "createdTime": "2026-12-20T03:00:00Z"}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["q"] == "'root' in parents and trashed = false"
        if "pageToken" not in request.url.params:
            return httpx.Response(200, json={"files": [folder, photo], "nextPageToken": "next"})
        return httpx.Response(200, json={"files": [video]})

    listing = drive(handler).list_folder(None)
    assert [f.name for f in listing.folders] == ["261220"]
    assert [o.name for o in listing.others] == ["a.mp4"]
    [found] = listing.photos
    assert (found.uploader_name, found.uploader_email) == ("김교사", "teacher@example.com")
    assert found.taken_at is not None and found.taken_at.isoformat() == "2026-12-20T11:30:00+09:00"


def test_shared_drive_photo_uses_last_modifier_and_ignores_broken_camera_time() -> None:
    photo = {
        "id": "p1", "name": "a.jpg", "mimeType": "image/jpeg", "createdTime": "2026-12-20T03:00:00Z",
        "lastModifyingUser": {"displayName": "이교사"}, "imageMediaMetadata": {"time": "0000:00:00 00:00:00"},
    }
    [found] = drive(lambda _: httpx.Response(200, json={"files": [photo]})).list_folder("f1").photos
    assert (found.uploader_name, found.uploader_email, found.taken_at) == ("이교사", None, None)


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_http_errors_become_source_errors(status: int) -> None:
    with pytest.raises(SourceError):
        drive(lambda _: httpx.Response(status)).download("p1")
