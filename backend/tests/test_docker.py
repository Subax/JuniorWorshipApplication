"""Docker 구성에서 바뀌면 자료가 새거나 열람 기록이 틀려지는 부분."""

import errno
import os
import re
import subprocess

import psycopg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import doors, fenced, main
from app.config import BACKEND, settings_from_env
from conftest import DATABASE_URL, World

DOCKER = BACKEND.parent / "deploy" / "docker"
COMPOSE = (DOCKER / "compose.yaml").read_text(encoding="utf-8")


def test_nothing_is_opened_on_the_mac_itself() -> None:
    assert not re.search(r"^\s*(ports|network_mode|privileged):", COMPOSE, re.MULTILINE)
    assert "docker.sock" not in COMPOSE


def test_only_cloudflared_can_tell_the_client_address() -> None:
    [trusted] = re.findall(r"FORWARDED_ALLOW_IPS: (\S+)", COMPOSE)
    [tunnel] = re.findall(r"ipv4_address: (\S+)", COMPOSE)
    assert trusted == tunnel
    # 자동으로 나눠 주는 주소(.128 이후)와 겹치면 다른 프로그램이 그 주소를 받을 수 있다.
    assert "ip_range: 172.30.58.128/25" in COMPOSE
    assert int(tunnel.rsplit(".", 1)[1]) < 128


def test_secrets_and_data_stay_out_of_the_image() -> None:
    allowed = [line for line in (BACKEND.parent / ".dockerignore").read_text(encoding="utf-8").split() if line.startswith("!")]
    assert allowed == ["!backend/app", "!backend/demo", "!backend/plans", "!backend/*.toml", "!backend/uv.lock", "!frontend", "!studio"]


def test_images_are_pinned_to_checked_contents() -> None:
    dockerfile = (DOCKER / "Dockerfile").read_text(encoding="utf-8")
    images = re.findall(r"^FROM (\S+)", dockerfile, re.MULTILINE) + re.findall(r"^\s+image: (\S+)", COMPOSE, re.MULTILINE)
    outside = [image for image in images if image != "juniorworship:local"]
    assert len(outside) == 5 and all(re.search(r"@sha256:[0-9a-f]{64}$", image) for image in outside)


def service(name: str) -> str:
    return re.split(rf"^  {name}:$", COMPOSE, flags=re.MULTILINE)[1].split("\n\n")[0]


def test_only_the_worker_has_the_master_password_and_the_backups() -> None:
    shared = COMPOSE.split("services:")[0].split("x-app: &app")[1]
    assert "env_file" not in shared and "volumes" not in shared
    assert [name for name in ("db", "app", "album", "worker", "tunnel") if "settings.env" in service(name)] == ["worker"]
    assert [name for name in ("db", "app", "album", "worker", "tunnel") if "JW_BACKUPS" in service(name)] == ["worker"]
    assert "entry" not in service("worker")
    # 외부 신청 서버는 앨범 사진을 읽기만 한다.
    assert re.findall(r"volumes: (.*)", service("album")) == ['["${JW_HOME}/data/photos:/jw/data/photos:ro"]']


def test_the_outside_forms_have_no_way_out() -> None:
    networks = COMPOSE.split("\nnetworks:\n")[1]
    assert re.findall(r"^  (\w+):\n    internal: true$", networks, re.MULTILINE) == ["data", "entry"]
    used = {name: set(re.findall(r"\w+", re.findall(r"networks: \[(.*)\]", service(name))[0])) for name in ("db", "app", "album", "worker")}
    assert used == {"db": {"data"}, "app": {"data", "entry", "out"}, "album": {"data", "entry"}, "worker": {"data", "out"}}
    # cloudflared와 app이 함께 있는 길은 고정 주소가 있는 entry뿐이어야 한다.
    assert "networks: { entry: { ipv4_address: 172.30.58.2 }, tunnel: {} }" in service("tunnel")


@pytest.mark.parametrize(("result", "open_to_the_mac"), [(0, True), (errno.ECONNREFUSED, True), (errno.EAGAIN, True), (errno.EHOSTUNREACH, False)])
def test_a_refused_port_still_means_the_mac_was_reached(result: int, open_to_the_mac: bool) -> None:
    assert fenced.reaches(lambda: result) is open_to_the_mac


def test_new_libraries_can_be_downloaded_behind_the_fence() -> None:
    """이미지는 docker0에서 만든다. 인터넷에서 돌아오는 답을 사설 주소라고 막으면 새 라이브러리가 있는 업데이트가 멈춘다."""
    fence = (DOCKER / "fence.sh").read_text(encoding="utf-8")
    answers = fence.index("-A JW-FENCE -o docker0 -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN")
    assert answers < fence.index("-j REJECT")
    update = (DOCKER / "jw.sh").read_text(encoding="utf-8").split("\nupdate() {")[1].split("\n}\n")[0]
    assert update.index("pull --ff-only") < update.index("if ! fence") < update.index("compose build")


def test_every_setting_has_a_place() -> None:
    """새 설정을 만들면 어느 서버가 받을지 app/doors.py에서 정해야 한다."""
    source = (BACKEND / "app" / "config.py").read_text(encoding="utf-8")
    read = set(re.findall(r"""(?:env\.get\(|env\[|_choice\()"([A-Z_]+)\"""", source))
    assert read == doors.APP | doors.KEPT | doors.MADE
    assert not doors.APP & doors.KEPT


def test_the_outside_doors_get_low_accounts_only(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    key = Fernet.generate_key().decode()
    master = "postgresql://jw:master-secret@localhost/x"
    env = {name: f"{name}-value" for name in doors.APP | doors.KEPT} | {
        "DATABASE_URL": DATABASE_URL, "FACE_KEY": key, "SECRETS_KEY": key, "PHOTO_SOURCE": "off", "FACE_ENGINE": "off", "UPDATER_PORT": "0", "SECURE_COOKIES": "1",
        "ACCESS": "anywhere", "CHURCH_FILE": str(BACKEND / "church.toml"), "APP_URL": "https://app.church.test", "PUBLIC_URL": "https://album.church.test",
        "DATA_DIR": str(world.settings.data_dir), "TABLET_PIN": "", "POSTGRES_PASSWORD": master,
    }
    given = {}
    for door in ("app", "album"):
        for name in os.environ.keys() & (doors.APP | doors.KEPT | doors.MADE):
            monkeypatch.delenv(name)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        text = doors.env_text(door, settings_from_env(), env)
        given[door] = dict(line.split("=", 1) for line in text.splitlines())
        assert master not in text and DATABASE_URL not in text and "BACKUP_DIR" not in text and "TABLET_PIN" not in text
        # 이 설정만으로 켜지고, 권한은 그 자리에 맞는다.
        for name in env:
            monkeypatch.delenv(name)
        for name, value in given[door].items():
            monkeypatch.setenv(name, value)
        client = TestClient(main.build() if door == "app" else main.build_public(), base_url=f"https://{door}.church.test")
        assert client.get("/api/church").status_code == 200
        for url in {value for name, value in given[door].items() if name.endswith("DATABASE_URL")}:
            with psycopg.connect(url) as conn:
                [row] = conn.execute("select rolsuper or rolcreatedb or rolcreaterole from pg_roles where rolname = current_user").fetchall()
                assert row == (False,)
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute("select * from audit.access_log")
    assert key not in given["album"].values() and not {"SECRETS_KEY", "GEMINI_API_KEY", "SOLAPI_SECRET"} & given["album"].keys()
    with psycopg.connect(given["album"]["DATABASE_URL"]) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("select password_hash from teachers")


def test_the_command_reads_well_and_explains_itself() -> None:
    script = DOCKER / "jw.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)
    shown = subprocess.run(["bash", str(script)], capture_output=True, text=True)
    assert shown.returncode == 1
    assert "jw.sh unpack" in shown.stdout


def test_turning_faces_on_gets_the_models_before_changing_the_setting() -> None:
    """모델을 받지 못했는데 설정부터 바꾸면 서버가 켜지지 않는다."""
    faces = (DOCKER / "jw.sh").read_text(encoding="utf-8").split("\nfaces() {")[1].split("\n}\n")[0]
    assert faces.index("app.install models") < faces.index('face_engine "$engine"') < faces.index("if ! start")
    # 평소에는 모델 폴더에 쓸 수 없고, 받는 동안에만 쓴다.
    assert re.findall(r"models:/jw/models(:ro)?", COMPOSE) == [":ro", ":ro"]
