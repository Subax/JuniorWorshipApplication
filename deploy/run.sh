#!/bin/bash
# launchd가 실행하는 시작 프로그램: run.sh <app|album|worker|updater> [주소]
# 점검 중이면 끝날 때까지 기다린다. 종료되면 launchd가 이 파일을 다시 실행한다.
source "$(dirname "$0")/common.sh"

main() { # 실행 중에 업데이트로 이 파일이 바뀌어도 안전하도록 전체를 먼저 읽는다.
  local name="$1" host="${2:-127.0.0.1}"
  mkdir -p "$RUN"
  # 번호를 먼저 적고 점검 여부를 확인한다. 순서가 바뀌면 점검 중에 앱이 켜질 수 있다.
  echo "$$" > "$RUN/$name.pid"
  cd "$REPO/backend"
  while [ "$name" != updater ] && [ -e "$HOLD" ]; do
    if [ "$name" = app ]; then
      .venv/bin/python -I "$REPO/deploy/waiting.py" "$HOLD" "$host" "$APP_PORT" "$UPDATER_PORT" || sleep 1
    else
      sleep 1
    fi
  done
  # 업데이트와 복원은 새 앱이 정상인지 확인한 뒤에 끝난다(update.sh의 journal). 그 전에 이전 자료로 돌아갈 수 있으므로
  # 그때까지 안내를 발송하거나 신청을 접수하지 않는다. 앨범은 앱이 켜진 것을 보고 시작하고, 작업 처리기는 끝까지 기다린다.
  # 앱이 끝내 켜지지 않아도 10분 뒤에는 시작한다.
  if [ "$name" = worker ] || [ "$name" = album ]; then
    for _ in $(seq 600); do
      [ -e "$RUN/journal" ] || break
      if [ "$name" = album ] && [ ! -e "$HOLD" ] && answers "$APP_PORT"; then break; fi
      sleep 1
    done
    # 기다리는 동안 이전 버전으로 돌아가는 점검이 시작되었으면 처음부터 다시 기다린다.
    if [ -e "$HOLD" ]; then exit 0; fi
  fi
  case "$name" in
    # 접속한 주소는 이 맥 안의 Caddy나 cloudflared가 알려 준 것만 믿는다.
    app) set -- uvicorn --factory --host "$host" --port "$APP_PORT" --forwarded-allow-ips 127.0.0.1 --no-server-header app.main:build ;;
    album) set -- uvicorn --factory --host "$host" --port "$ALBUM_PORT" --forwarded-allow-ips 127.0.0.1 --no-server-header app.main:build_public ;;
    worker) set -- python -m app.worker ;;
    updater) set -- python -m app.updater ;;
    *) echo "모르는 프로그램입니다: $name"; exit 1 ;;
  esac
  exec uv run --no-sync --env-file "$ENV_FILE" "$@"
}

main "$@"
exit
