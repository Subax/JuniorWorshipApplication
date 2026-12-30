"""Docker 구성에서 바뀌면 자료가 새거나 열람 기록이 틀려지는 부분."""

import re
import subprocess

from app.config import BACKEND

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
    assert "ip_range: 172.30.57.128/25" in COMPOSE
    assert int(tunnel.rsplit(".", 1)[1]) < 128


def test_secrets_and_data_stay_out_of_the_image() -> None:
    allowed = [line for line in (BACKEND.parent / ".dockerignore").read_text(encoding="utf-8").split() if line.startswith("!")]
    assert allowed == ["!backend/app", "!backend/demo", "!backend/plans", "!backend/*.toml", "!backend/uv.lock", "!frontend", "!studio"]


def test_the_command_reads_well_and_explains_itself() -> None:
    script = DOCKER / "jw.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)
    shown = subprocess.run(["bash", str(script)], capture_output=True, text=True)
    assert shown.returncode == 1
    assert "jw.sh unpack" in shown.stdout
