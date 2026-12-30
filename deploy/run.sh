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
  case "$name" in
    app) set -- uvicorn --factory --host "$host" --port "$APP_PORT" app.main:build ;;
    album) set -- uvicorn --factory --host "$host" --port "$ALBUM_PORT" app.main:build_public ;;
    worker) set -- python -m app.worker ;;
    updater) set -- python -m app.updater ;;
    *) echo "모르는 프로그램입니다: $name"; exit 1 ;;
  esac
  exec uv run --no-sync --env-file "$ENV_FILE" "$@"
}

main "$@"
exit
