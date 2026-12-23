# install.sh와 update.sh가 함께 쓰는 값과 함수.
set -Eeuo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export HOMEBREW_PREFIX="${HOMEBREW_PREFIX:-/opt/homebrew}"
export PATH="$HOMEBREW_PREFIX/opt/postgresql@18/bin:$HOMEBREW_PREFIX/bin:$PATH"
ENV_FILE="$HOME/JuniorWorship/settings.env"
DAEMONS=/Library/LaunchDaemons
LABEL=kr.juniorworship
DATABASE=juniorworship

say() { printf '\n▶ %s\n' "$*"; }

run_app() { (cd "$REPO/backend" && uv run --no-sync --env-file "$ENV_FILE" "$@"); }

build() {
  (cd "$REPO/backend" && uv sync --locked --no-dev --quiet)
  (cd "$REPO/frontend" && npm ci --silent && npm run build --silent >/dev/null)
}

stop() {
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

start() {
  for name in "$@"; do sudo launchctl bootstrap system "$DAEMONS/$LABEL.$name.plist"; done
}

healthy() {
  for port in 8000 8001; do
    for try in $(seq 30); do
      if curl -fsS -o /dev/null "http://127.0.0.1:$port/api/church" 2>/dev/null; then break; fi
      if [ "$try" = 30 ]; then return 1; fi
      sleep 1
    done
  done
}
