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

tunnel_ready() { curl -fsS -o /dev/null --max-time 5 --noproxy 127.0.0.1 http://127.0.0.1:20241/ready 2>/dev/null; }

from_outside() { curl -fsS -o /dev/null --max-time 20 "$1/api/church" 2>/dev/null; } # 인터넷을 거쳐 이 맥의 앱이 답하는지

command -v brew >/dev/null || { echo "Homebrew가 필요합니다. https://brew.sh 의 안내대로 설치한 뒤 다시 실행해 주세요."; exit 1; }

say "필요한 프로그램 설치"
brew install postgresql@18 uv node
(cd "$REPO/backend" && uv sync --locked --no-dev --quiet)

say "맥 사양, 저장 공간, 암호화 상태 확인"
(cd "$REPO/backend" && uv run --no-sync python -m app.install check)

say "교회 설정"
(cd "$REPO/backend" && uv run --no-sync python -m app.install settings)
# 인터넷에서 들어오는 문. 고른 방법 하나만 설치하고 실행한다.
if grep -q '^CONNECT=tunnel' "$ENV_FILE"; then DOOR=cloudflared; else DOOR=caddy; fi
brew install "$DOOR"

say "얼굴 모델 내려받기 (약 260MB, 인터넷 속도에 따라 10분 정도)"
(cd "$REPO/backend" && uv run --no-sync python -m app.install models)

say "화면 만들기"
build

say "자동 실행 등록 (맥 비밀번호 입력 필요)"
plists="$(mktemp -d)"
trap 'rm -rf "$plists"' EXIT
(cd "$REPO/backend" && uv run --no-sync python -m app.install services "$plists")
unregister caddy cloudflared updater worker album app postgres
rm -f "$HOLD" "$RUN/journal"
# 전에 고른 문이 맥을 다시 켰을 때 함께 열리지 않게 한다.
sudo rm -f "$DAEMONS/$LABEL.caddy.plist" "$DAEMONS/$LABEL.cloudflared.plist"
sudo install -o root -g wheel -m 644 "$plists"/*.plist "$DAEMONS/"
register postgres
for _ in $(seq 30); do if pg_isready -q -h localhost; then break; fi; sleep 1; done
if ! psql -h localhost -d postgres -tAc "select 1 from pg_database where datname = '$DATABASE'" | grep -q 1; then
  createdb -h localhost "$DATABASE"
fi
register app album worker updater "$DOOR"
healthy || { echo "앱이 시작되지 않았습니다. ~/JuniorWorship/logs/app.log를 확인해 주세요."; exit 1; }

if [ "$(psql -h localhost -d "$DATABASE" -tAc "select count(*) from teachers where role = 'admin'")" = 0 ]; then
  say "첫 관리자 등록"
  run_app python -m app.create_admin
fi

say "첫 백업"
run_app python -m app.backup run

if [ "$DOOR" = cloudflared ]; then
  say "Cloudflare Tunnel 연결 확인"
  app_url="$(sed -n 's/^APP_URL=//p' "$ENV_FILE")"
  album_url="$(sed -n 's/^PUBLIC_URL=//p' "$ENV_FILE")"
  for _ in $(seq 30); do if tunnel_ready; then break; fi; sleep 1; done
  if ! tunnel_ready; then
    echo "Tunnel이 아직 연결되지 않았습니다. 열쇠가 틀렸으면 $JW_HOME/tunnel.token을 지우고 다시 실행해 주세요. 기록은 $JW_HOME/logs/cloudflared.log에 있습니다."
  elif from_outside "$app_url" && from_outside "$album_url"; then
    echo "두 주소가 모두 열립니다."
  else
    echo "Tunnel은 연결되었습니다. Cloudflare 화면의 터널에서 'Add route', 'Published application'으로 두 주소를 추가해 주세요."
    echo "  $app_url → http://127.0.0.1:$APP_PORT"
    echo "  $album_url → http://127.0.0.1:$ALBUM_PORT"
  fi
fi

say "설치 완료"
echo "휴대폰에서 $(grep '^APP_URL=' "$ENV_FILE" | cut -d= -f2-) 주소를 열어 주세요."
if grep -q '^ACCESS=church' "$ENV_FILE"; then
  echo "교회 와이파이에 연결한 기기에서만 열립니다."
else
  run_app python -m app.create_admin code
fi
