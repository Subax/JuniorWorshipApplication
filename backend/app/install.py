"""맥미니 설치 프로그램이 사용하는 설정 만들기. deploy/install.sh에서 실행한다.

python -m app.install check           맥 사양 확인
python -m app.install settings        비밀 설정 파일과 교회 설정 파일 만들기 (이미 있으면 유지)
python -m app.install models          얼굴 모델 내려받기 (이미 있으면 유지)
python -m app.install services <폴더> launchd와 Caddy 설정 파일 만들기
"""

import hashlib
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import requests
from cryptography.fernet import Fernet

from app.config import BACKEND
from app.faces import AuraFaceEngine

LABEL = "kr.juniorworship"
DATABASE = "juniorworship"
MIN_FREE_GB = 50
HOST = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}")
# 백그라운드 프로그램이 macOS의 개인정보 보호 기능 때문에 읽지 못하는 위치.
PROTECTED = ("Desktop", "Documents", "Downloads", "Library/Mobile Documents")


@dataclass(frozen=True)
class Model:
    """내려받을 얼굴 모델. 내용이 바뀌면 설치를 멈추도록 커밋과 sha256을 고정한다."""

    file_name: str
    url: str
    sha256: str


MODELS = (
    Model(
        AuraFaceEngine.DETECTOR,
        "https://huggingface.co/opencv/face_detection_yunet/resolve/3cc26e7f1014a5ee5d74a42acee58bafc9d0a310/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    Model(
        AuraFaceEngine.RECOGNIZER,
        "https://huggingface.co/fal/AuraFace-v1/resolve/af6d057c9b0ec4071d4c49c80e3539258798b609/glintr100.onnx",
        "a7933ea5330113b01c9b60351d8f4c33003f145d8470ac5f0e52ee2effe25c60",
    ),
)


@dataclass(frozen=True)
class Place:
    """설치 위치. home은 자료와 설정이 있는 폴더."""

    user: str
    user_home: Path
    brew: Path

    @property
    def home(self) -> Path:
        return self.user_home / "JuniorWorship"

    @property
    def env_file(self) -> Path:
        return self.home / "settings.env"

    @property
    def postgres(self) -> Path:
        return self.brew / "opt" / "postgresql@18" / "bin"

    @property
    def path(self) -> str:
        return f"{self.postgres}:{self.brew / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin"


@dataclass(frozen=True)
class Answers:
    app_host: str
    album_host: str
    backup_dir: str


def env_text(place: Place, answers: Answers, face_key: str, secrets_key: str) -> str:
    return f"""# 비밀 설정. 다른 사람에게 보내거나 저장소에 올리지 않는다.
DATABASE_URL=postgresql://{place.user}@localhost/{DATABASE}
DATA_DIR="{place.home / 'data'}"
CHURCH_FILE="{place.home / 'church.toml'}"
MODEL_DIR="{place.home / 'models'}"
FACE_KEY={face_key}
# 화면에서 저장한 연결 열쇠의 암호화 열쇠. 잃으면 연결 열쇠만 다시 입력한다.
SECRETS_KEY={secrets_key}
APP_URL=https://{answers.app_host}
PUBLIC_URL=https://{answers.album_host}
BACKUP_DIR="{answers.backup_dir}"

# 구글, 카카오, 솔라피, Gemini의 열쇠는 앱의 설정 화면에서 입력한다. 아래에 적은 값은 화면에 저장한 값이 없을 때 쓴다.
PHOTO_SOURCE=off
GOOGLE_KEY_FILE="{place.home / 'google.json'}"
GOOGLE_FOLDER_ID=
GOOGLE_EVENT_FOLDER_ID=

# 동의서 준비가 끝나면 off를 opencv로 바꾼다. 얼굴 모델은 설치 프로그램이 내려받는다.
FACE_ENGINE=off

# 카카오 로그인 (카카오 디벨로퍼스의 REST API 키와 클라이언트 시크릿)
KAKAO_KEY=
KAKAO_SECRET=

# 알림톡 (솔라피)
SOLAPI_KEY=
SOLAPI_SECRET=
"""


def caddyfile(answers: Answers) -> str:
    return f"""# 교회 앱: 교회 와이파이에서만 응답한다.
{answers.app_host} {{
	@outside not remote_ip private_ranges
	abort @outside
	encode
	# handle로 묶으면 위의 abort보다 먼저 실행되어 교회 밖에서도 열린다.
	reverse_proxy /maintenance/* 127.0.0.1:8002
	reverse_proxy 127.0.0.1:8000
}}

# 보호자 앨범: 외부 공개. 명단과 교사 기능이 없는 별도 서버다. 신청 화면, 목사님의 원고 링크, 입금 알림도 이 주소로 받는다.
{answers.album_host} {{
	encode
	reverse_proxy 127.0.0.1:8001
}}
"""


def services(place: Place) -> dict[str, dict[str, object]]:
    """로그인하지 않아도 맥미니가 켜지면 실행되는 프로그램들."""
    run = ["/bin/bash", str(BACKEND.parent / "deploy" / "run.sh")]
    commands = {
        "postgres": [str(place.postgres / "postgres"), "-D", str(place.brew / "var" / "postgresql@18")],
        "app": [*run, "app"],
        "album": [*run, "album"],
        "worker": [*run, "worker"],
        "updater": [*run, "updater"],
        "caddy": [str(place.brew / "bin" / "caddy"), "run", "--config", str(place.home / "Caddyfile")],
    }
    return {
        name: {
            "Label": f"{LABEL}.{name}",
            "ProgramArguments": command,
            "UserName": place.user,
            "WorkingDirectory": str(BACKEND),
            "EnvironmentVariables": {"PATH": place.path, "HOME": str(place.user_home), "LC_ALL": "en_US.UTF-8", "JW_HOME": str(place.home)},
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": str(place.home / "logs" / f"{name}.log"),
            "StandardErrorPath": str(place.home / "logs" / f"{name}.log"),
        }
        for name, command in commands.items()
    }


def problems(system: str, machine: str, free_gb: float, disk_encrypted: bool, repo: Path, user_home: Path) -> list[str]:
    """설치를 막는 문제. 비어 있으면 설치할 수 있다."""
    found = []
    if system != "Darwin" or machine != "arm64":
        found.append("애플 실리콘(M1 이후) 맥이 필요합니다.")
    if free_gb < MIN_FREE_GB:
        found.append(f"저장 공간이 {MIN_FREE_GB}GB 이상 필요합니다. 현재 {free_gb:.0f}GB입니다.")
    if not disk_encrypted:
        found.append("FileVault가 꺼져 있습니다. 시스템 설정 > 개인정보 보호 및 보안 > FileVault에서 켜 주세요.")
    if any(repo.is_relative_to(user_home / folder) for folder in PROTECTED):
        found.append(f"프로그램 폴더를 {user_home} 바로 아래로 옮겨 주세요. 현재 위치는 자동 실행이 차단됩니다.")
    return found


def _ask(question: str, valid: re.Pattern[str] | None = None) -> str:
    while True:
        answer = input(f"{question}: ").strip()
        if answer and (valid is None or valid.fullmatch(answer)):
            return answer
        print("형식을 다시 확인해 주세요.")


def _ask_all() -> Answers:
    app_host = _ask("교회 앱 주소 (예: app.example.kr)", HOST)
    album_host = _ask("보호자 앨범 주소 (예: album.example.kr)", HOST)
    while album_host == app_host:
        album_host = _ask("두 주소는 서로 달라야 합니다. 보호자 앨범 주소", HOST)
    while True:
        backup = Path(_ask("백업 폴더 (예: /Volumes/백업디스크/주니어워십)"))
        if backup.is_dir():
            return Answers(app_host, album_host, str(backup))
        print("폴더를 찾을 수 없습니다. 외장 SSD를 연결하고 폴더를 먼저 만들어 주세요.")


def _saved_answers(env_file: Path) -> Answers:
    values = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', env_file.read_text(encoding="utf-8"), re.MULTILINE))
    return Answers(
        values["APP_URL"].removeprefix("https://"), values["PUBLIC_URL"].removeprefix("https://"), values["BACKUP_DIR"]
    )


def make_settings(place: Place) -> None:
    for folder in ("data", "models", "logs"):
        (place.home / folder).mkdir(parents=True, exist_ok=True)
    place.home.chmod(0o700)
    if not (place.home / "church.toml").exists():
        shutil.copy(BACKEND / "church.toml", place.home / "church.toml")
    if place.env_file.exists():
        print(f"기존 설정을 유지합니다: {place.env_file}")
        return
    text = env_text(place, _ask_all(), Fernet.generate_key().decode(), Fernet.generate_key().decode())
    # 처음부터 본인만 읽을 수 있는 파일로 만든다.
    with open(os.open(place.env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        file.write(text)


def fetch_models(folder: Path, models: tuple[Model, ...] = MODELS) -> None:
    """모두 받아 확인한 파일만 제 이름으로 바꾼다. 중간에 끊기면 다시 실행한다."""
    folder.mkdir(parents=True, exist_ok=True)
    for model in models:
        target = folder / model.file_name
        if target.exists():
            continue
        partial = target.with_suffix(".part")
        digest = hashlib.sha256()
        with requests.get(model.url, stream=True, timeout=60) as response, partial.open("wb") as file:
            response.raise_for_status()
            total = int(response.headers.get("Content-Length", 0))
            for chunk in response.iter_content(1 << 20):
                digest.update(chunk)
                file.write(chunk)
                if total:
                    print(f"\r{model.file_name} {file.tell() * 100 // total}%", end="", flush=True)
        print()
        if digest.hexdigest() != model.sha256:
            partial.unlink()
            raise SystemExit(f"얼굴 모델 파일이 예상과 달라 설치를 멈췄습니다: {model.file_name}")
        partial.replace(target)


def write_services(place: Place, target: Path) -> None:
    (place.home / "Caddyfile").write_text(caddyfile(_saved_answers(place.env_file)), encoding="utf-8")
    target.mkdir(parents=True, exist_ok=True)
    for name, service in services(place).items():
        (target / f"{LABEL}.{name}.plist").write_bytes(plistlib.dumps(service))


def main() -> None:
    command, *rest = sys.argv[1:] or [""]
    user_home = Path.home()
    place = Place(os.environ["USER"], user_home, Path(os.environ.get("HOMEBREW_PREFIX", "/opt/homebrew")))
    if command == "check":
        vault = subprocess.run(["fdesetup", "status"], capture_output=True, text=True).stdout
        found = problems(
            platform.system(), platform.machine(), shutil.disk_usage(user_home).free / 1e9,
            "FileVault is On" in vault, BACKEND.parent, user_home,
        )
        if found:
            raise SystemExit("\n".join(found))
    elif command == "settings":
        make_settings(place)
    elif command == "models":
        fetch_models(Path(rest[0]) if rest else place.home / "models")
    elif command == "services" and rest:
        write_services(place, Path(rest[0]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
