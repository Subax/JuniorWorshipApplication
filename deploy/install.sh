#!/bin/bash
# 맥미니 첫 설치. 다시 실행해도 기존 자료와 설정은 유지된다.
source "$(dirname "$0")/common.sh"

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
stop caddy worker album app postgres
sudo install -o root -g wheel -m 644 "$plists"/*.plist "$DAEMONS/"
start postgres
for _ in $(seq 30); do if pg_isready -q -h localhost; then break; fi; sleep 1; done
if ! psql -h localhost -d postgres -tAc "select 1 from pg_database where datname = '$DATABASE'" | grep -q 1; then
  createdb -h localhost "$DATABASE"
fi
start app album worker caddy
healthy || { echo "앱이 시작되지 않았습니다. ~/JuniorWorship/logs/app.log를 확인해 주세요."; exit 1; }

if [ "$(psql -h localhost -d "$DATABASE" -tAc "select count(*) from teachers where role = 'admin'")" = 0 ]; then
  say "첫 관리자 등록"
  run_app python -m app.create_admin
fi

say "첫 백업"
run_app python -m app.backup run

say "설치 완료"
echo "교회 와이파이에 연결한 휴대폰에서 $(grep '^APP_URL=' "$ENV_FILE" | cut -d= -f2-) 주소를 열어 주세요."
