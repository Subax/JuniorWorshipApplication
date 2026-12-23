#!/bin/bash
# 새 버전 적용. 먼저 백업하고, 새 버전이 시작되지 않으면 이전 버전과 자료로 돌아간다.
source "$(dirname "$0")/common.sh"

main() {
  cd "$REPO"
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "프로그램 파일이 수정되어 있어 업데이트를 멈췄습니다."; exit 1
  fi
  old="$(git rev-parse HEAD)"
  git fetch --quiet
  if [ "$old" = "$(git rev-parse '@{upstream}')" ]; then echo "이미 최신 버전입니다."; exit 0; fi

  say "앱을 멈추고 백업"
  # 괄호 안의 명령이 실패하면 trap이 안과 밖에서 두 번 실행되므로 바깥에서만 처리한다.
  trap '[ "$BASH_SUBSHELL" != 0 ] || start_again' ERR
  stop worker album app
  snapshot="$(run_app python -m app.backup run)"

  say "새 버전 설치"
  trap '[ "$BASH_SUBSHELL" != 0 ] || roll_back' ERR
  git merge --quiet --ff-only '@{upstream}'
  build
  start app album worker
  healthy
  trap - ERR
  say "업데이트 완료: $(git log -1 --format='%cd %s' --date=short)"
  exit 0
}

start_again() {
  trap - ERR
  echo "백업에 실패해서 업데이트하지 않았습니다. 백업 디스크를 확인해 주세요."
  start app album worker
  exit 1
}

roll_back() {
  trap - ERR
  say "새 버전에 문제가 있어 이전 버전으로 돌아갑니다"
  stop worker album app
  git reset --quiet --keep "$old"
  build
  # 새 버전이 바꾼 자료는 지우지 않고 이름만 바꿔 남겨 둔다.
  failed="${DATABASE}_failed_$(date +%y%m%d%H%M%S)"
  psql -h localhost -d postgres -qc "alter database $DATABASE rename to $failed"
  createdb -h localhost "$DATABASE"
  run_app python -m app.backup restore "$snapshot" --database-only
  start app album worker
  healthy
  echo "이전 버전으로 돌아왔습니다. 문제가 생긴 자료는 $failed 이름으로 남아 있습니다."
  exit 1
}

main
