import hashlib
import os
import plistlib
import re
import subprocess
import sys
import tomllib
from dataclasses import replace
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from threading import Thread

import pytest

from app import install
from app.config import BACKEND, Access, settings_from_env
from app.install import Answers, Model, Place, problems

ANSWERS = Answers("app.church.test", "album.church.test", "/Volumes/백업 디스크/주니어워십", connect="router")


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
    assert settings.secure_cookies and settings.access == "anywhere" and settings.asks_new_devices


def test_services_hold_no_secrets(place: Place, tmp_path: Path) -> None:
    install.write_services(place, tmp_path / "plists")
    files = list((tmp_path / "plists").iterdir())
    assert len(files) == 6
    for file in files:
        assert values(place)["FACE_KEY"].encode() not in file.read_bytes()
        service = plistlib.loads(file.read_bytes())
        assert service["UserName"] == "mini" and service["KeepAlive"]
        assert service["WorkingDirectory"] == str(BACKEND)


@pytest.mark.parametrize("access", ["anywhere", "church"])
def test_the_work_app_answers_only_where_it_was_told(access: Access) -> None:
    app, album = install.caddyfile(replace(ANSWERS, access=access)).split("# 보호자 앨범")
    assert "app.church.test" in app and "8000" in app
    assert ("abort @outside" in app and "abort @tunnel" in app) == (access == "church")
    # 이 맥의 cloudflared는 127.0.0.1로 접속한다. 교회 안으로 보면 인터넷의 모든 접속이 통과한다.
    assert not re.search(r"remote_ip.*(127\.|private_ranges|::1)", app)
    # 접속한 주소는 이 맥 안에서 알려 준 것만 믿는다.
    assert "trusted_proxies static 127.0.0.1/32 ::1/128\n" in app and "trusted_proxies_strict" in app
    # Caddy는 handle을 abort보다 먼저 실행하므로 handle을 쓰면 교회 밖에서도 열린다.
    rules = [line for line in app.splitlines() if not line.strip().startswith("#")]
    assert "/maintenance/* 127.0.0.1:8002" in app and not any("handle" in line for line in rules)
    assert "maintenance" not in album
    assert "album.church.test" in album and "abort" not in album and "8001" in album
    assert not re.search(r"reverse_proxy.* (?!127\.0\.0\.1:)\S+$", app + album, re.MULTILINE)


def test_the_installer_asks_where_the_app_opens(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(*lines: str) -> Access:
        given = iter(lines)
        monkeypatch.setattr("builtins.input", lambda _="": next(given))
        return install._ask_access()

    assert [answer(""), answer("1"), answer("x", "2")] == ["anywhere", "anywhere", "church"]
    # 이전 버전으로 설치한 맥에서는 한 번 묻고 적어 둔다. 묻지 않고 교회 밖에 열지 않는다.
    old = place.env_file.read_text().replace("ACCESS=anywhere\n", "")
    place.env_file.write_text(old)
    monkeypatch.setattr("builtins.input", lambda _="": "2")
    install.make_settings(place)
    assert values(place)["ACCESS"] == "church" and place.env_file.read_text().startswith(old)
    assert install._saved_answers(place.env_file).access == "church"
    install.make_settings(place)
    assert place.env_file.read_text().count("ACCESS=") == 1


TOKEN = "eyJ" + "dmlydHVhbC10dW5uZWwtdG9rZW4" * 6 + "="
"""가상의 열쇠."""


def tunnel(place: Place) -> None:
    text = place.env_file.read_text().replace("CONNECT=router", "CONNECT=tunnel")
    place.env_file.write_text(text)


def test_the_tunnel_takes_the_place_of_caddy(place: Place, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert "caddy" in install.services(place) and "cloudflared" not in install.services(place)
    tunnel(place)
    # Cloudflare 화면의 명령어를 통째로 붙여 넣어도 열쇠만 남긴다. 입력한 글자는 화면에 보이지 않는다.
    given = iter(["", "가상", f"sudo cloudflared service install {TOKEN}"])
    monkeypatch.setattr("getpass.getpass", lambda _="": next(given))
    install.make_settings(place)
    key = place.home / "tunnel.token"
    assert key.read_text() == TOKEN and key.stat().st_mode & 0o777 == 0o600
    assert TOKEN not in place.env_file.read_text() + capsys.readouterr().out
    install.make_settings(place)  # 이미 있으면 다시 묻지 않는다.

    install.write_services(place, tmp_path / "plists")
    files = {file.name.split(".")[2]: file.read_bytes() for file in (tmp_path / "plists").iterdir()}
    assert "cloudflared" in files and "caddy" not in files and not (place.home / "Caddyfile").exists()
    assert not any(TOKEN.encode() in body for body in files.values())
    command = plistlib.loads(files["cloudflared"])["ProgramArguments"]
    # 실행 중인 프로그램의 목록에서도 열쇠가 보이지 않도록 파일의 위치만 넘긴다.
    assert command[-2:] == ["--token-file", str(key)] and "--token" not in command
    assert command[command.index("--metrics") + 1].startswith("127.0.0.1:")


def test_the_installer_asks_how_to_connect(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(*lines: str) -> str:
        given = iter(lines)
        monkeypatch.setattr("builtins.input", lambda _="": next(given))
        return install._ask_connect()

    assert [answer(""), answer("1"), answer("3", "2")] == ["tunnel", "tunnel", "router"]
    # 교회 안에서만 여는 서버는 Tunnel을 거친 접속을 모두 거절하므로 묻지 않는다.
    place.env_file.write_text(place.env_file.read_text().replace("CONNECT=router\n", "").replace("ACCESS=anywhere", "ACCESS=church"))
    monkeypatch.setattr("builtins.input", lambda _="": pytest.fail("묻지 않아야 한다"))
    install.make_settings(place)
    assert values(place)["CONNECT"] == "router"
    tunnel(place)
    with pytest.raises(SystemExit, match="ACCESS"):
        install.make_settings(place)


def test_the_install_script_starts_only_the_chosen_door() -> None:
    script = (BACKEND.parent / "deploy" / "install.sh").read_text()
    # 이전에 고른 방법이 다음에 맥을 켰을 때 다시 시작되지 않게 한다.
    assert 'unregister caddy cloudflared' in script and 'rm -f "$DAEMONS/$LABEL.caddy.plist" "$DAEMONS/$LABEL.cloudflared.plist"' in script
    assert 'register app album worker updater "$DOOR"' in script


def test_every_program_listens_only_inside_the_mac(place: Place) -> None:
    commands = {name: " ".join(service["ProgramArguments"]) for name, service in install.services(place).items()}  # type: ignore[arg-type]
    assert "listen_addresses=localhost" in commands["postgres"]
    run = (BACKEND.parent / "deploy" / "run.sh").read_text()
    assert 'host="${2:-127.0.0.1}"' in run and run.count('--host "$host"') == 2
    assert all(commands[name].endswith(f"run.sh {name}") for name in ("app", "album", "updater"))
    assert 'host="127.0.0.1", port=settings.updater_port' in (BACKEND / "app" / "updater.py").read_text()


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


def test_models_are_fetched_in_docker_where_no_mac_user_is_known(tmp_path: Path) -> None:
    """jw.sh faces on이 컨테이너에서 실행하는 명령. 이미 받은 파일이 있으면 내려받지 않고 끝난다."""
    for model in install.MODELS:
        (tmp_path / model.file_name).write_bytes(b"kept")
    command = [sys.executable, "-m", "app.install", "models", str(tmp_path)]
    done = subprocess.run(command, cwd=BACKEND, env={"HOME": "/tmp", "PATH": os.environ["PATH"]}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
