"""Docker에서 앱을 켜기 전의 준비: python -m app.doors app|album

가장 높은 권한의 비밀번호를 가진 관리용 자리에서 표와 권한을 최신으로 맞추고, 업무 서버와 신청 화면이 각각 받을 설정만 출력한다.
밖에서 접속하는 두 서버는 데이터베이스의 최고 권한과 백업 위치를 알지 못하게 된다.
"""

import argparse
import base64
import hmac
import os
from collections.abc import Mapping

from app.config import Settings, settings_from_env
from app.db import role_url
from app.main import prepare
from app.zones import ALBUM_ROLE, APP_ROLE, ORDER_ROLE

ALBUM = frozenset({"DATA_DIR", "CHURCH_FILE", "SECURE_COOKIES", "ACCESS", "APP_URL", "PUBLIC_URL"})
"""신청 화면과 앨범이 받는 설정. 외부 서비스의 키는 하나도 없다."""
APP = ALBUM | {
    "FACE_KEY", "PHOTO_SOURCE", "FACE_ENGINE", "MODEL_DIR", "GOOGLE_KEY_FILE", "GOOGLE_FOLDER_ID", "GOOGLE_EVENT_FOLDER_ID", "DEMO_DRIVE_DIR",
    "SOLAPI_KEY", "SOLAPI_SECRET", "KAKAO_KEY", "KAKAO_SECRET", "KAKAO_JS_KEY", "GEMINI_API_KEY", "SECRETS_KEY", "UPDATER_PORT",
}
KEPT = frozenset({"DATABASE_URL", "BACKUP_DIR", "TABLET_PIN"})
"""관리용 자리에만 있는 설정."""
MADE = frozenset({"DATABASE_READY", "ORDERS_DATABASE_URL"})
"""여기에서 만드는 설정."""


def env_text(door: str, settings: Settings, env: Mapping[str, str]) -> str:
    def url(role: str) -> str:
        return role_url(settings.database_url, role, settings.face_key)

    if door == "app":
        given = {name: env[name] for name in sorted(APP) if name in env} | {"DATABASE_URL": url(APP_ROLE)}
    else:
        given = {name: env[name] for name in sorted(ALBUM) if name in env} | {
            "DATABASE_URL": url(ALBUM_ROLE),
            "ORDERS_DATABASE_URL": url(ORDER_ROLE),
            # 얼굴 정보를 여는 열쇠 대신, 거꾸로 알아낼 수 없는 다른 열쇠를 준다. 접속 횟수를 셀 때 주소를 숨기는 데만 쓴다.
            "FACE_KEY": base64.urlsafe_b64encode(hmac.digest(settings.face_key.encode(), b"album", "sha256")).decode(),
        }
    given["DATABASE_READY"] = "1"
    if any("\n" in value for value in given.values()):
        raise SystemExit("설정 값에 줄바꿈이 있습니다. settings.env를 확인해 주세요.")
    return "".join(f"{name}={value}\n" for name, value in given.items())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("door", choices=("app", "album"))
    door = parser.parse_args().door
    settings = settings_from_env()
    prepare(settings)
    print(env_text(door, settings, os.environ), end="")


if __name__ == "__main__":
    main()
