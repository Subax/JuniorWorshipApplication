#!/bin/bash
# 업데이트, 백업, 복원, 다시 시작. 터미널과 업데이트 도우미(app.updater)가 함께 쓴다.
#   update.sh [update]        먼저 백업하고, 새 버전이 시작되지 않으면 이전 버전과 자료로 돌아간다
#   update.sh backup          지금 백업
#   update.sh restore <폴더>  백업한 자료로 바꾼다. 실패하면 원래 자료로 돌아간다
#   update.sh restart         앱 다시 시작
#   update.sh check           새 버전의 바뀐 점 (도우미가 읽는 형식)
#   update.sh recover         작업 도중 맥이 꺼졌으면 이전 상태로 돌린다 (도우미가 켜질 때 실행)
# '▶'로 시작하는 줄은 도우미의 진행 상황 화면에 단계로 표시된다.
source "$(dirname "$0")/common.sh"
exec 3>&1 # 출력을 숨긴 명령이 실패해도 trap의 안내는 보이게 한다.
JOURNAL="$RUN/journal" # 도중에 꺼졌을 때 무엇을 되돌릴지 적어 둔다.

note() { echo "$1=$2" >> "$JOURNAL"; }
noted() { sed -n "s/^$1=//p" "$JOURNAL" 2>/dev/null | tail -1; }

sql() { psql -h localhost -d postgres -v ON_ERROR_STOP=1 -qtAc "$1"; }

exists() { [ "$(sql "select 1 from pg_database where datname = '$1'")" = 1 ]; }

rename_database() { # 지금 이름, 새 이름. 남아 있는 연결을 끊고 바꾼다.
  local try
  for try in 1 2 3 4 5; do
    sql "select pg_terminate_backend(pid) from pg_stat_activity where datname = '$1' and pid <> pg_backend_pid()" >/dev/null
    if sql "alter database \"$1\" rename to \"$2\""; then return 0; fi
    sleep 1
  done
  return 1
}

load_backup() { # 백업 폴더, 지금 자료에 붙일 이름. 지금 자료는 지우지 않고 이름만 바꿔 남겨 둔다.
  if exists "$DATABASE"; then rename_database "$DATABASE" "$2"; fi
  createdb -h localhost "$DATABASE"
  run_app python -m app.backup restore "$1" --database-only
}

build_old() { # 인터넷이 끊겨도 돌아갈 수 있도록 화면은 새로 만들지 않고 보관한 것을 쓴다.
  if [ ! -d "$RUN/dist" ]; then build; return; fi
  (cd backend && uv sync --locked --no-dev --quiet) || return 1
  rm -rf frontend/dist
  cp -R "$RUN/dist" frontend/dist
}

fetch_new() {
  local problem
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "프로그램 파일이 수정되어 있어 업데이트할 수 없습니다."; return 1
  fi
  if ! git rev-parse '@{upstream}' >/dev/null 2>&1; then echo "새 버전을 받을 저장소가 연결되어 있지 않습니다."; return 1; fi
  if ! problem="$(LC_ALL=C GIT_TERMINAL_PROMPT=0 git fetch --quiet 2>&1)"; then
    echo "$problem" >&2
    case "$problem" in
      *"could not read Username"* | *"Authentication failed"* | *"Permission denied"* | *"ot found"* | *"access rights"* | *"error: 403"*)
        echo "저장소를 읽을 권한이 없습니다. 맥미니의 터미널에서 저장소 로그인을 확인해 주세요." ;;
      *"Could not resolve"* | *"Failed to connect"* | *"timed out"*)
        echo "인터넷에 연결되지 않아 새 버전을 확인하지 못했습니다." ;;
      *) echo "새 버전을 확인하지 못했습니다. 업데이트 기록(update.log)을 확인해 주세요." ;;
    esac
    return 1
  fi
}

check() {
  fetch_new || exit 1
  git log -1 --format='now%x09%cs%x09%s'
  git log --format='new%x09%cs%x09%s' 'HEAD..@{upstream}'
}

update() {
  fetch_new || exit 1
  old="$(git rev-parse HEAD)"
  if [ "$old" = "$(git rev-parse '@{upstream}')" ]; then echo "이미 최신 버전입니다."; exit 0; fi

  say "앱을 멈추고 백업"
  hold || exit 1
  # 괄호 안의 명령이 실패하면 trap이 안과 밖에서 두 번 실행되므로 바깥에서만 처리한다.
  trap '[ "$BASH_SUBSHELL" != 0 ] || start_again "백업에 실패해서 업데이트하지 않았습니다. 백업 디스크를 확인해 주세요." >&3' ERR
  snapshot="$(run_app python -m app.backup run)"
  rm -rf "$RUN/dist"
  if [ -d frontend/dist ]; then cp -R frontend/dist "$RUN/dist"; fi
  note old "$old"
  note snapshot "$snapshot"

  say "새 버전 설치"
  trap '[ "$BASH_SUBSHELL" != 0 ] || roll_back >&3' ERR
  git merge --quiet --ff-only '@{upstream}' >/dev/null
  build
  say "새 버전 시작"
  release
  healthy
  trap - ERR
  rm -f "$JOURNAL"
  echo "업데이트가 완료되었습니다: $(git log -1 --format='%s')"
}

start_again() { # 아직 아무것도 바꾸지 않았을 때
  trap - ERR
  echo "$1"
  rm -f "$JOURNAL"
  busy || release
  exit 1
}

roll_back() {
  trap - ERR
  local failed
  say "새 버전에 문제가 있어 이전 버전으로 복구"
  hold
  git reset --quiet --hard "$old"  # 시작할 때 고친 파일이 없음을 확인했다. 도중에 꺼져 반쯤 바뀐 파일도 되돌린다.
  build_old
  failed="${DATABASE}_failed_$(date +%y%m%d%H%M%S)"
  load_backup "$snapshot" "$failed" >/dev/null
  say "이전 버전 시작"
  release
  healthy
  rm -f "$JOURNAL"
  echo "이전 버전으로 돌아왔습니다. 문제가 생긴 자료는 $failed 이름으로 남아 있습니다."
  exit 1
}

restore() {
  wanted="$1"
  say "앱을 멈추고 지금 자료를 백업"
  hold || exit 1
  trap '[ "$BASH_SUBSHELL" != 0 ] || start_again "백업에 실패해서 복원하지 않았습니다. 백업 디스크를 확인해 주세요." >&3' ERR
  run_app python -m app.backup run --keep "$wanted" >/dev/null

  say "백업한 자료로 바꾸기"
  aside="${DATABASE}_before_$(date +%y%m%d%H%M%S)"
  note aside "$aside"
  trap '[ "$BASH_SUBSHELL" != 0 ] || put_back >&3' ERR
  load_backup "$wanted" "$aside" >/dev/null
  # 계정, 로그인, 열람 기록은 되돌리지 않는다. 이전 백업으로 바꿔 기록을 지우거나 끊은 기기를 되살리지 못한다.
  run_app python -m app.backup carry "$aside" >/dev/null
  say "앱 시작"
  release
  healthy
  trap - ERR
  rm -f "$JOURNAL"
  # 방금 백업했으므로 바꾸기 전 자료를 따로 남기지 않는다.
  dropdb -h localhost "$aside"
  echo "복원이 완료되었습니다. 계정과 로그인은 그대로입니다. 백업 이후에 동의를 철회하거나 영구 삭제한 학생은 앱에서 다시 처리해 주세요."
}

put_back() {
  trap - ERR
  say "복원에 문제가 있어 원래 자료로 복구"
  hold
  if exists "$aside"; then
    if exists "$DATABASE"; then rename_database "$DATABASE" "${aside}_failed" && dropdb -h localhost "${aside}_failed"; fi
    rename_database "$aside" "$DATABASE"
  fi
  release
  healthy
  rm -f "$JOURNAL"
  echo "복원하지 못해 원래 자료로 돌아왔습니다."
  exit 1
}

restart() {
  say "앱 다시 시작"
  hold || exit 1
  trap '[ "$BASH_SUBSHELL" != 0 ] || start_again "앱이 시작되지 않았습니다. 기록 파일(app.log)을 확인해 주세요." >&3' ERR
  release
  healthy
  trap - ERR
  echo "앱이 다시 시작되었습니다."
}

recover() {
  if busy; then exit 0; fi
  if [ ! -e "$HOLD" ] && [ ! -e "$JOURNAL" ]; then exit 0; fi
  for _ in $(seq 60); do if pg_isready -q -h localhost; then break; fi; sleep 1; done
  old="$(noted old)"; snapshot="$(noted snapshot)"; aside="$(noted aside)"
  # 새 버전이 이미 정상으로 실행 중이면 그대로 둔다.
  if [ ! -e "$HOLD" ] && healthy; then
    if [ -n "$aside" ] && exists "$aside"; then dropdb -h localhost "$aside"; fi
    rm -f "$JOURNAL"
    exit 0
  fi
  if [ -n "$aside" ]; then put_back; fi
  if [ -n "$old" ] && [ -n "$snapshot" ]; then roll_back; fi
  start_again "작업 도중에 꺼져서 앱을 다시 시작했습니다. 자료와 버전은 바뀌지 않았습니다."
}

main() {
  cd "$REPO"
  mkdir -p "$RUN"
  case "${1:-update}" in
    update) update ;;
    backup) say "백업"; run_app python -m app.backup run >/dev/null; echo "백업이 완료되었습니다." ;;
    restore) restore "$2" ;;
    restart) restart ;;
    check) check ;;
    recover) recover ;;
    *) echo "모르는 작업입니다: $1"; exit 1 ;;
  esac
  exit 0
}

main "$@"
