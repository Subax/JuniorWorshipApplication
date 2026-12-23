import plistlib
import tomllib
from pathlib import Path

import pytest

from app import install
from app.config import BACKEND, settings_from_env
from app.install import Answers, Place, problems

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
    assert len(files) == 5
    for file in files:
        assert values(place)["FACE_KEY"].encode() not in file.read_bytes()
        service = plistlib.loads(file.read_bytes())
        assert service["UserName"] == "mini" and service["KeepAlive"]
        assert service["WorkingDirectory"] == str(BACKEND)


def test_only_the_album_answers_outside_the_church() -> None:
    app, album = install.caddyfile(ANSWERS).split("# 보호자 앨범")
    assert "app.church.test" in app and "abort @outside" in app and "8000" in app
    assert "album.church.test" in album and "abort" not in album and "8001" in album
