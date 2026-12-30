# 설치, 시작, 업데이트 프로그램이 함께 쓰는 값과 함수. macOS의 기본 bash(3.2)에서 동작해야 한다.
set -Eeuo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export HOMEBREW_PREFIX="${HOMEBREW_PREFIX:-/opt/homebrew}"
export PATH="$HOMEBREW_PREFIX/opt/postgresql@18/bin:$HOMEBREW_PREFIX/bin:$PATH"
# 자료와 설정이 있는 폴더. 개발 서버는 JuniorWorshipDev를 쓴다.
export JW_HOME="${JW_HOME:-$HOME/JuniorWorship}"
export UPDATER_PORT="${UPDATER_PORT:-8002}"
APP_PORT="${JW_APP_PORT:-8000}"
ALBUM_PORT="${JW_ALBUM_PORT:-8001}"
ENV_FILE="$JW_HOME/settings.env"
DATABASE="$(sed -n 's|^DATABASE_URL=.*/\([A-Za-z0-9_]*\).*$|\1|p' "$ENV_FILE" 2>/dev/null || true)"
DATABASE="${DATABASE:-juniorworship}"
RUN="$JW_HOME/run"
HOLD="$RUN/maintenance" # 이 파일이 있는 동안 run.sh는 앱을 시작하지 않고 기다린다.

say() { printf '\n▶ %s\n' "$*"; }

# macOS의 bash 3.2는 괄호로 묶은 명령이 실패하면 ERR trap 없이 끝난다. 괄호 뒤에는 항상 || return 1을 쓴다.
run_app() { (cd "$REPO/backend" && uv run --no-sync --env-file "$ENV_FILE" "$@") || return 1; }

build() {
  (cd "$REPO/backend" && uv sync --locked --no-dev --quiet) || return 1
  (cd "$REPO/frontend" && npm ci --silent >/dev/null && npm run build --silent >/dev/null) || return 1
}

family() { # 번호 → 그 프로그램과 그 아래에서 실행된 프로그램의 번호
  local child
  echo "$1"
  for child in $(pgrep -P "$1" || true); do family "$child"; done
}

runs() { # 번호, 명령의 일부 → 그 번호가 아직 같은 프로그램인지. 재시동 뒤에는 다른 프로그램의 번호일 수 있다.
  ps -ww -o command= -p "$1" 2>/dev/null | grep -qE "$2"
}

busy() { # 다른 점검 작업이 진행 중인지
  local owner
  owner="$(cat "$HOLD" 2>/dev/null || true)"
  [ -n "$owner" ] && [ "$owner" != "$$" ] && runs "$owner" 'update\.sh'
}

# 앱을 멈추고 시작하지 못하게 한다. 같은 사용자의 프로그램만 종료하므로 관리자 암호가 필요 없다.
hold() {
  local name pid part pids="" alive
  if busy; then echo "다른 점검 작업이 진행 중입니다."; return 1; fi
  for name in worker album app; do
    [ -e "$RUN/$name.pid" ] || { echo "자동 실행 설정이 이전 방식입니다. 설치 프로그램을 한 번 다시 실행해 주세요."; return 1; }
  done
  echo "$$" > "$HOLD"
  for name in worker album app; do
    case "$name" in app) part='app\.main:build' ;; album) part='app\.main:build_public' ;; worker) part='app\.worker' ;; esac
    pid="$(cat "$RUN/$name.pid")"
    if [ -n "$pid" ] && runs "$pid" "(deploy/run\.sh $name|$part)( |\$)"; then pids="$pids $(family "$pid" | tr '\n' ' ')"; fi
  done
  # shellcheck disable=SC2086
  [ -z "$pids" ] || kill -TERM $pids 2>/dev/null || true
  for _ in $(seq 20); do
    alive=""
    for pid in $pids; do if kill -0 "$pid" 2>/dev/null; then alive=1; fi; done
    [ -n "$alive" ] || return 0
    sleep 1
  done
  # shellcheck disable=SC2086
  kill -KILL $pids 2>/dev/null || true
  sleep 1
}

release() { rm -f "$HOLD"; }

answers() { # 포트 → 그 서버가 화면에 답하는지
  curl -fsS -o /dev/null --max-time 10 --noproxy 127.0.0.1 "http://127.0.0.1:$1/api/church" 2>/dev/null
}

healthy() {
  local port try
  for port in "$APP_PORT" "$ALBUM_PORT"; do
    for try in $(seq "${JW_HEALTH_SECONDS:-60}"); do
      if answers "$port"; then continue 2; fi
      sleep 1
    done
    return 1
  done
}
