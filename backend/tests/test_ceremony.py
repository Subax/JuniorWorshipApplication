"""시상식의 영상과 음악. 화면이 부르는 파일이 모두 있고, 아이패드를 포함한 브라우저에서 바로 재생되는 형식인지 확인한다."""

import re

from fastapi.testclient import TestClient

from app.api import create_app
from app.config import BACKEND
from conftest import FakeLinks, World

SCREENS = BACKEND.parent / "frontend"
MEDIA = SCREENS / "public" / "ceremony"
CODE = "".join(path.read_text() for path in sorted((SCREENS / "src" / "screens" / "ceremony").glob("*.ts*")))
CLIPS = sorted(set(re.findall(r'"((?:movie|friends)-\w+)"', CODE)))
SOUNDS = [f"{style}-{name}" for style in ("movie", "friends") for name in ("open", "loop", "announce", "reveal", "end")]


def test_every_film_can_start_before_it_is_fully_loaded() -> None:
    assert len(CLIPS) == 7
    for name in CLIPS:
        film = (MEDIA / f"{name}.mp4").read_bytes()
        assert film[4:8] == b"ftyp" and 0 < film.find(b"moov") < film.find(b"mdat"), name
        assert b"avc1" in film and b"mp4a" not in film, f"{name}: 소리가 없는 H.264 영상이어야 저절로 재생된다."
        assert (MEDIA / f"{name}.jpg").read_bytes()[:2] == b"\xff\xd8", f"{name}: 영상을 못 여는 기기의 정지 그림"


def test_every_sound_is_there_and_the_whole_set_stays_small() -> None:
    for name in SOUNDS:
        assert (MEDIA / f"{name}.m4a").read_bytes()[4:8] == b"ftyp", name
    files = {path.name for path in MEDIA.iterdir()}
    assert files == {f"{name}.m4a" for name in SOUNDS} | {f"{name}.{kind}" for name in CLIPS for kind in ("mp4", "jpg")}
    assert sum(path.stat().st_size for path in MEDIA.iterdir()) < 25_000_000


def test_the_server_sends_parts_of_a_film(world: World) -> None:
    """사파리는 영상의 일부를 먼저 요청하고, 서버가 일부만 보내지 않으면 재생하지 않는다."""
    app = create_app(world.settings, world.app_pool, FakeLinks(world.drive, world.events, None, world.ai_model), world.engine, SCREENS / "public")
    part = TestClient(app).get(f"/ceremony/{CLIPS[0]}.mp4", headers={"range": "bytes=0-1"})
    assert (part.status_code, len(part.content), part.headers["content-type"]) == (206, 2, "video/mp4")
    assert part.headers["content-range"].startswith("bytes 0-1/") and "content-encoding" not in part.headers
    assert "media-src 'self' blob:" in part.headers["content-security-policy"]
