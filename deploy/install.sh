#!/bin/bash
# 맥미니 첫 설치. 다시 실행해도 기존 자료와 설정은 유지된다.
source "$(dirname "$0")/common.sh"
DAEMONS=/Library/LaunchDaemons
LABEL=kr.juniorworship

unregister() {
  for name in "$@"; do
    sudo launchctl bootout "system/$LABEL.$name" 2>/dev/null || true
  done
  # 종료가 끝나기 전에 다시 등록하면 launchd가 거절한다.
  for name in "$@"; do
    for _ in $(seq 30); do
      sudo launchctl print "system/$LABEL.$name" >/dev/null 2>&1 || break
      sleep 1
    done
  done
}

register() {
  for name in "$@"; do sudo launchctl bootstrap system "$DAEMONS/$LABEL.$name.plist"; done
}

command -v brew >/dev/null || { echo "Homebrew가 필요합니다. https://brew.sh 의 안내대로 설치한 뒤 다시 실행해 주세요."; exit 1; }

say "필요한 프로그램 설치"
brew install postgresql@18 uv node caddy
(cd "$REPO/backend" && uv sync --locked --no-dev --quiet)

say "맥 사양, 저장 공간, 암호화 상태 확인"
(cd "$REPO/backend" && uv run --no-sync python -m app.install check)

say "교회 설정"
(cd "$REPO/backend" && uv run --no-sync python -m app.install settings)

say "얼굴 모델 내려받기 (약 260MB, 인터넷 속도에 따라 10분 정도)"
(cd "$REPO/backend" && uv run --no-sync python -m app.install models)

say "화면 만들기"
build

say "자동 실행 등록 (맥 비밀번호 입력 필요)"
plists="$(mktemp -d)"
trap 'rm -rf "$plists"' EXIT
(cd "$REPO/backend" && uv run --no-sync python -m app.install services "$plists")
unregister caddy updater worker album app postgres
rm -f "$HOLD" "$RUN/journal"
sudo install -o root -g wheel -m 644 "$plists"/*.plist "$DAEMONS/"
register postgres
for _ in $(seq 30); do if pg_isready -q -h localhost; then break; fi; sleep 1; done
if ! psql -h localhost -d postgres -tAc "select 1 from pg_database where datname = '$DATABASE'" | grep -q 1; then
  createdb -h localhost "$DATABASE"
fi
register app album worker updater caddy
healthy || { echo "앱이 시작되지 않았습니다. ~/JuniorWorship/logs/app.log를 확인해 주세요."; exit 1; }

if [ "$(psql -h localhost -d "$DATABASE" -tAc "select count(*) from teachers where role = 'admin'")" = 0 ]; then
  say "첫 관리자 등록"
  run_app python -m app.create_admin
fi

say "첫 백업"
run_app python -m app.backup run

say "설치 완료"
echo "휴대폰에서 $(grep '^APP_URL=' "$ENV_FILE" | cut -d= -f2-) 주소를 열어 주세요."
if grep -q '^ACCESS=church' "$ENV_FILE"; then
  echo "교회 와이파이에 연결한 기기에서만 열립니다."
else
  run_app python -m app.create_admin code
fi
