import hashlib
import plistlib
import tomllib
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from threading import Thread

import pytest

from app import install
from app.config import BACKEND, settings_from_env
from app.install import Answers, Model, Place, problems

ANSWERS = Answers("app.church.test", "album.church.test", "/Volumes/백업 디스크/주니어워십")


@pytest.fixture
def place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Place:
    monkeypatch.setattr(install, "_ask_all", lambda: ANSWERS)
    place = Place("mini", tmp_path / "mini", Path("/opt/homebrew"))
    install.make_settings(place)
    return place


def values(place: Place) -> dict[str, str]:
    lines = [line for line in place.env_file.read_text().splitlines() if line and not line.startswith("#")]
    return {name: value.strip('"') for name, value in (line.split("=", 1) for line in lines)}


def test_check_names_every_problem() -> None:
    home = Path("/Users/mini")
    assert problems("Darwin", "arm64", 200, True, home / "app", home) == []
    assert len(problems("Darwin", "x86_64", 10, False, home / "Documents" / "app", home)) == 4


def test_settings_are_private_and_survive_a_second_run(place: Place) -> None:
    first = place.env_file.read_text()
    assert place.env_file.stat().st_mode & 0o777 == 0o600
    install.make_settings(place)
    assert place.env_file.read_text() == first
    assert tomllib.loads((place.home / "church.toml").read_text())["church"]["name"]


def test_app_reads_the_installed_settings(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in values(place).items():
        monkeypatch.setenv(name, value)
    settings = settings_from_env()
    assert settings.backup_dir == Path(ANSWERS.backup_dir)
    assert settings.app_url == "https://app.church.test"
    assert settings.photo_source == settings.face_engine == "off"
    assert settings.secure_cookies


def test_services_hold_no_secrets(place: Place, tmp_path: Path) -> None:
    install.write_services(place, tmp_path / "plists")
    files = list((tmp_path / "plists").iterdir())
    assert len(files) == 6
    for file in files:
        assert values(place)["FACE_KEY"].encode() not in file.read_bytes()
        service = plistlib.loads(file.read_bytes())
        assert service["UserName"] == "mini" and service["KeepAlive"]
        assert service["WorkingDirectory"] == str(BACKEND)


def test_only_the_album_answers_outside_the_church() -> None:
    app, album = install.caddyfile(ANSWERS).split("# 보호자 앨범")
    assert "app.church.test" in app and "abort @outside" in app and "8000" in app
    # Caddy는 handle을 abort보다 먼저 실행하므로 handle을 쓰면 교회 밖에서도 열린다.
    rules = [line for line in app.splitlines() if not line.strip().startswith("#")]
    assert "/maintenance/* 127.0.0.1:8002" in app and not any("handle" in line for line in rules)
    assert "maintenance" not in album
    assert "album.church.test" in album and "abort" not in album and "8001" in album


def test_only_verified_models_are_installed(tmp_path: Path) -> None:
    class Files(SimpleHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"model")

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Files)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/m"
    good = Model("good.onnx", url, hashlib.sha256(b"model").hexdigest())
    install.fetch_models(tmp_path, (good,))
    assert (tmp_path / "good.onnx").read_bytes() == b"model"
    with pytest.raises(SystemExit, match="bad.onnx"):
        install.fetch_models(tmp_path, (good, Model("bad.onnx", url, "0" * 64)))
    server.shutdown()
    assert [file.name for file in tmp_path.iterdir()] == ["good.onnx"]
    install.fetch_models(tmp_path, (good,))  # 이미 있으면 다시 받지 않는다.
