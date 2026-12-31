import io
import os
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.documents import SHEET, Shelf
from app.forms import Refused
from app.sources import FOLDER_TYPE, KST, Entry, GoogleDrive
from conftest import World, picture
from demo.drive import DemoDocuments
from demo.seed import fill_documents


def workbook() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "결산"
    for row in (["항목", "예산", "비율", "날짜"], ["간식", 150000, 0.5, datetime(2026, 12, 23)]):
        sheet.append(row)
    sheet["B2"].number_format, sheet["C2"].number_format = "#,##0", "0%"
    book.create_sheet("메모").append(["둘째 시트"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture
def teacher(world: World) -> TestClient:
    admin = world.client()
    assert admin.get("/api/drive/folder").status_code == 403
    admin.put("/api/settings/modules", json={"on": ["drive"]})
    drive = world.events
    drive.put_file("root", "261223_달란트시장", FOLDER_TYPE)
    drive.put_file("261223_달란트시장", "사진", FOLDER_TYPE)
    drive.put_file("261223_달란트시장", "달란트시장 결산", SHEET, workbook())
    drive.put_file("사진", "가게.jpg", "image/jpeg", picture(0))
    drive.put_file("root", "순서 초안")
    drive.put_file("someone-else", "남의 문서")
    return world.client("park", role="teacher")


def test_folders_open_and_keep_the_way_back(teacher: TestClient) -> None:
    top = teacher.get("/api/drive/folder").json()
    assert (top["path"], [f["name"] for f in top["folders"]], [f["view"] for f in top["files"]]) == ([], ["261223_달란트시장"], ["pdf"])
    inner = teacher.get("/api/drive/folder", params={"id": "사진"}).json()
    assert [f["name"] for f in inner["path"]] == ["261223_달란트시장", "사진"]
    assert [(f["name"], f["view"]) for f in inner["files"]] == [("가게.jpg", "image")]


def test_nothing_outside_the_connected_folder_opens(world: World, teacher: TestClient) -> None:
    world.events.put_file("someone-else", "남의 폴더", FOLDER_TYPE)
    for path in ("file", "file/view", "file/table", "file/download"):
        for outside in ("남의 문서", "없는 문서", "root", "사진"):
            assert teacher.get(f"/api/drive/{path}", params={"id": outside}).status_code == 404
    for outside in ("남의 폴더", "someone-else", "순서 초안"):
        assert teacher.get("/api/drive/folder", params={"id": outside}).status_code == 404
    assert world.events.loads == []
    assert "남의" not in teacher.get("/api/drive/recent").text + teacher.get("/api/drive/search?q=남의").text


def test_search_finds_words_anywhere_in_the_name(teacher: TestClient) -> None:
    [found] = teacher.get("/api/drive/search", params={"q": "결산 시장"}).json()
    assert (found["name"], found["folder"]) == ("달란트시장 결산", "261223_달란트시장")
    assert len(teacher.get("/api/drive/recent").json()) == 3


def test_a_document_is_kept_until_it_changes(world: World, teacher: TestClient) -> None:
    def view() -> bytes:
        answer = teacher.get("/api/drive/file/view", params={"id": "순서 초안"})
        assert answer.headers["content-type"] == "application/pdf"
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert "script-src 'none'" in answer.headers["content-security-policy"]
        assert answer.headers["content-disposition"].startswith("inline")
        return answer.content

    assert view() == view() == b"%PDF-1.4"
    assert world.events.loads == ["순서 초안"]
    world.events.put_file("root", "순서 초안", data=b"%PDF-1.7", modified=datetime(2026, 12, 24, tzinfo=KST))
    assert view() == b"%PDF-1.7"


def test_a_sheet_is_shown_as_a_table(world: World, teacher: TestClient) -> None:
    answer = teacher.get("/api/drive/file/table", params={"id": "달란트시장 결산"}).json()
    assert answer["sheets"] == [
        {"name": "결산", "rows": [["항목", "예산", "비율", "날짜"], ["간식", "150,000", "50%", "2026-12-23"]], "cut": False},
        {"name": "메모", "rows": [["둘째 시트"]], "cut": False},
    ]
    saved = teacher.get("/api/drive/file/download", params={"id": "달란트시장 결산"})
    # 파일 안에 아이의 정보가 있을 수 있으므로 연 사람을 남긴다.
    with world.pool.connection() as conn:
        log = conn.execute("select action, target from audit.access_log where action like '드라이브%' order by id").fetchall()
    assert log == [{"action": "드라이브 파일 열람", "target": "달란트시장 결산"}, {"action": "드라이브 파일 내려받기", "target": "달란트시장 결산"}]
    assert saved.headers["content-disposition"].endswith(".xlsx") and "attachment" in saved.headers["content-disposition"]


def test_risky_files_are_only_downloaded(world: World, teacher: TestClient) -> None:
    page = b"<script>alert(1)</script>"
    for name, mime in (("그림.svg", "image/svg+xml"), ("쪽.html", "text/html"), ("공문.hwp", "application/x-hwp")):
        world.events.put_file("root", name, mime, page)
        assert teacher.get("/api/drive/file/view", params={"id": name}).status_code == 409
        saved = teacher.get("/api/drive/file/download", params={"id": name})
        assert saved.content == page and saved.headers["content-type"] == "application/octet-stream"
    world.events.put_file("root", "가짜.pdf", "application/pdf", page)
    assert teacher.get("/api/drive/file/view", params={"id": "가짜.pdf"}).status_code == 409
    world.events.put_file("root", "설문", "application/vnd.google-apps.form")
    assert teacher.get("/api/drive/file", params={"id": "설문"}).json()["view"] == "link"
    assert teacher.get("/api/drive/file/download", params={"id": "설문"}).status_code == 409
    world.events.put_file("root", "큰 파일.zip", "application/zip", size=60 * 1024 * 1024)
    assert "50MB" in teacher.get("/api/drive/file/download", params={"id": "큰 파일.zip"}).json()["detail"]
    assert world.events.loads.count("큰 파일.zip") == 0


def test_videos_play_in_pieces(world: World, teacher: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.documents.PART", 100)
    film = bytes(range(250))
    world.events.put_file("root", "여는 영상.mov", "video/quicktime", film, size=len(film))

    def play(asked: str | None) -> httpx.Response:
        return teacher.get("/api/drive/file/video", params={"id": "여는 영상.mov"}, headers={"range": asked} if asked else {})

    assert teacher.get("/api/drive/file", params={"id": "여는 영상.mov"}).json()["view"] == "video"
    first = play("bytes=0-")
    assert (first.status_code, first.content, first.headers["content-range"]) == (206, film[:100], "bytes 0-99/250")
    assert first.headers["content-type"] == "video/mp4" and first.headers["cache-control"] == "private, no-store"
    for asked, start, end in (("bytes=200-", 200, 249), ("bytes=10-19", 10, 19), ("bytes=-30", 220, 249), ("bytes=240-999", 240, 249)):
        answer = play(asked)
        assert (answer.status_code, answer.content) == (206, film[start : end + 1]), asked
    outside = play("bytes=250-")
    assert (outside.status_code, outside.headers["content-range"]) == (416, "bytes */250")
    assert (play(None).status_code, play(None).content) == (200, film)
    saved = teacher.get("/api/drive/file/download", params={"id": "여는 영상.mov"})
    assert saved.content == film and saved.headers["content-type"] == "application/octet-stream"
    # 파일을 통째로 받지 않고, 여러 번 나누어 받아도 재생 기록은 하나만 남긴다.
    assert "여는 영상.mov" not in world.events.loads
    with world.pool.connection() as conn:
        log = conn.execute("select action from audit.access_log where action like '드라이브%' order by id").fetchall()
    assert [row["action"] for row in log] == ["드라이브 파일 재생", "드라이브 파일 내려받기"]
    world.events.put_file("root", "공문.hwp", "application/x-hwp")
    assert teacher.get("/api/drive/file/video", params={"id": "공문.hwp"}).status_code == 409
    assert teacher.get("/api/drive/file/video", params={"id": "없는 파일"}).status_code == 404


def test_google_sends_only_the_asked_piece() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["alt"] == "media" and request.headers["range"] == "bytes=2-4"
        whole = b"0123456789"
        return httpx.Response(206, content=whole[2:5]) if request.url.path.endswith("/new") else httpx.Response(200, content=whole)

    drive = GoogleDrive(httpx.Client(transport=httpx.MockTransport(handler)), "root")
    assert drive.part("new", 2, 4) == drive.part("ignores", 2, 4) == b"234"


def test_the_shelf_drops_old_files_and_stays_under_its_limit(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path / "drive")
    shelf.MAX_BYTES = 25  # type: ignore[misc]
    for number in range(4):
        entry = Entry(str(number), "파일", "text/plain", "root", None, datetime(2026, 12, 23, tzinfo=KST))
        shelf.get(entry, lambda: b"0123456789")
        for age, path in enumerate(sorted((tmp_path / "drive").iterdir(), key=lambda each: each.stat().st_mtime, reverse=True)):
            os.utime(path, (path.stat().st_mtime - age, path.stat().st_mtime - age))
    assert len(list((tmp_path / "drive").iterdir())) == 3  # 두 개를 남기고 하나를 새로 받았다.
    for path in (tmp_path / "drive").iterdir():
        os.utime(path, (0, 0))
    shelf.get(entry, lambda: b"new")
    assert len(list((tmp_path / "drive").iterdir())) == 1


def test_google_requests_follow_the_documented_fields() -> None:
    file = {
        "id": "d1", "name": "초안", "mimeType": "application/vnd.google-apps.document", "parents": ["f1"],
        "modifiedTime": "2026-12-20T03:00:00.000Z", "lastModifyingUser": {"displayName": "김교사"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/drive/v3/files")
        if path == "/d1/export":
            assert request.url.params["mimeType"] == "application/pdf"
            return httpx.Response(403)
        if path == "/d1":
            assert "parents" in request.url.params["fields"]
            return httpx.Response(200, json=file)
        if path == "/trashed":
            return httpx.Response(200, json={**file, "trashed": True})
        if path:
            return httpx.Response(404)
        assert request.url.params["q"] == "('f1' in parents or 'f2' in parents) and trashed = false"
        return httpx.Response(200, json={"files": [{**file, "size": "12"}]})

    drive = GoogleDrive(httpx.Client(transport=httpx.MockTransport(handler)), "root")
    entry = drive.entry("d1")
    assert entry is not None and (entry.parent, entry.editor, entry.size) == ("f1", "김교사", None)
    assert drive.entry("gone") is drive.entry("trashed") is drive.entry("../about?x=") is None
    assert [each.size for each in drive.children(["f1", "f2"])] == [12]
    with pytest.raises(Refused, match="10MB"):
        drive.export("d1", "application/pdf")


def test_the_demo_folder_works_like_google_drive(tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "demo-events"
    fill_documents(root)
    (tmp_path / "secret.txt").write_text("비밀")
    (root / "밖으로.txt").symlink_to(tmp_path / "secret.txt")
    demo = DemoDocuments(root)
    assert demo.entry("../secret.txt") is demo.entry("밖으로.txt") is demo.entry(str(tmp_path / "secret.txt")) is None
    (root / "밖으로.txt").unlink()
    world.events = demo  # type: ignore[assignment]
    admin = world.client()
    admin.put("/api/settings/modules", json={"on": ["drive"]})
    recent = admin.get("/api/drive/recent").json()
    assert {file["view"] for file in recent} == {"pdf", "table", "image", "video", "download"}
    for file in recent:
        path = {"table": "table", "download": "download", "video": "video"}.get(file["view"], "view")
        assert admin.get(f"/api/drive/file/{path}", params={"id": file["id"]}).status_code == 200, file
