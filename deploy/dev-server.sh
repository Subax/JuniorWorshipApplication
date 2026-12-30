#!/bin/bash
# 개발 서버. 가상 자료만 담아 이 맥에서 계속 실행한다. 다시 실행하면 현재 코드로 새로 빌드하고 자료는 유지한다.
# 실제 학생 정보를 쓰는 교회 서버는 install.sh로 설치한다.
[ -e "$HOME/JuniorWorship/settings.env" ] && { echo "교회 서버가 설치된 맥에서는 개발 서버를 실행하지 않습니다."; exit 1; }
export JW_HOME="$HOME/JuniorWorshipDev"
source "$(dirname "$0")/common.sh"

HOME_DIR="$JW_HOME"
AGENTS="$HOME/Library/LaunchAgents"
LABEL=kr.juniorworship.dev
DATABASE=jw_dev
DOMAIN="gui/$(id -u)"

agent() { # 이름, 접속을 받을 주소
  local name="$1"
  local plist="$AGENTS/$LABEL.$name.plist"
  uv run --no-project python - "$plist" "$LABEL.$name" "$REPO/backend" "$HOME_DIR/logs/$name.log" "$PATH" "$JW_HOME" \
    /bin/bash "$REPO/deploy/run.sh" "$@" <<'PY'
import plistlib, sys
plist, label, folder, log, path, home, *command = sys.argv[1:]
with open(plist, "wb") as file:
    plistlib.dump({
        "Label": label, "ProgramArguments": command, "WorkingDirectory": folder,
        "EnvironmentVariables": {"PATH": path, "LC_ALL": "en_US.UTF-8", "JW_HOME": home},
        "RunAtLoad": True, "KeepAlive": True, "StandardOutPath": log, "StandardErrorPath": log,
    }, file)
PY
  launchctl bootstrap "$DOMAIN" "$plist"
}

say "필요한 프로그램 설치"
for tool in postgresql@18 uv node; do brew list "$tool" >/dev/null 2>&1 || brew install "$tool"; done
brew services start postgresql@18
for _ in $(seq 30); do if pg_isready -q -h localhost; then break; fi; sleep 1; done

say "화면 만들기"
build

say "설정과 가상 자료"
mkdir -p "$HOME_DIR/logs" "$HOME_DIR/backups" "$AGENTS"
chmod 700 "$HOME_DIR"
if [ ! -e "$ENV_FILE" ]; then
  key="$(cd "$REPO/backend" && uv run --no-sync python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")"
  (umask 077; cat > "$ENV_FILE" <<ENV
# 개발 서버 설정. 가상 자료 전용이다. 저장소에 올리지 않는다.
DATABASE_URL=postgresql://$USER@localhost/$DATABASE
DATA_DIR="$HOME_DIR/data"
DEMO_DRIVE_DIR="$HOME_DIR/demo-drive"
FACE_KEY=$key
PHOTO_SOURCE=demo
FACE_ENGINE=demo
SECURE_COOKIES=0
TABLET_PIN=
DEMO_PASSWORD=$(openssl rand -hex 6)
ENV
  )
fi
# 업데이트와 복원에는 백업 폴더가 필요하다. 이전에 설치한 개발 서버에도 추가한다.
grep -q '^BACKUP_DIR=' "$ENV_FILE" || echo "BACKUP_DIR=\"$HOME_DIR/backups\"" >> "$ENV_FILE"
# 신청 화면과 원고 링크의 주소. 같은 와이파이의 휴대폰에서 열어 볼 수 있다.
grep -q '^PUBLIC_URL=' "$ENV_FILE" || echo "PUBLIC_URL=http://$(scutil --get LocalHostName).local:8001" >> "$ENV_FILE"
if ! psql -h localhost -d postgres -tAc "select 1 from pg_database where datname = '$DATABASE'" | grep -q 1; then
  createdb -h localhost "$DATABASE"
fi

say "서버 시작"
for name in updater app album worker; do launchctl bootout "$DOMAIN/$LABEL.$name" 2>/dev/null || true; done
for name in updater app album worker; do
  for _ in $(seq 30); do launchctl print "$DOMAIN/$LABEL.$name" >/dev/null 2>&1 || break; sleep 1; done
done
rm -f "$HOLD" "$RUN/journal"
if [ "$(psql -h localhost -d "$DATABASE" -tAc "select to_regclass('teachers') is null")" = t ]; then
  run_app python -m demo.seed
fi
# 앱이 먼저 데이터베이스를 새 버전으로 바꾼 뒤 앨범과 사진 정리를 시작한다.
agent app 0.0.0.0
for _ in $(seq 60); do curl -fsS -o /dev/null http://127.0.0.1:8000/api/church 2>/dev/null && break; sleep 1; done
agent album 0.0.0.0
agent worker
agent updater
healthy || { echo "서버가 시작되지 않았습니다. $HOME_DIR/logs를 확인해 주세요."; exit 1; }
# 이전에 만든 개발 서버에도 한 해 일정을 등록한다. 이미 있거나 앱에서 지운 일정은 다시 등록하지 않는다.
for plan in "$REPO"/backend/plans/*.json; do
  run_app python -m app.plan "$plan" || echo "일정을 등록하지 못했습니다: $plan"
done

say "개발 서버 실행 중"
echo "이 맥: http://localhost:8000"
echo "같은 와이파이의 다른 기기: http://$(scutil --get LocalHostName).local:8000"
echo "아이디는 demo, 비밀번호는 $ENV_FILE 의 DEMO_PASSWORD 값입니다."
