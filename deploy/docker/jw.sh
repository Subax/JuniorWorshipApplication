#!/bin/bash
# Docker로 실행하는 서버. 어느 맥에서나 같은 명령으로 설치하고, 다른 맥으로 옮긴다.
#   jw.sh setup demo <주소> [신청 화면 주소]   가상 자료로 새 서버. 예: setup demo https://pinah.win https://album.pinah.win
#   jw.sh setup real <주소> [신청 화면 주소]   실제 교회 서버. 첫 관리자를 등록한다
#   jw.sh tunnel                                Cloudflare에 연결해 인터넷에 연다. 처음 한 번은 브라우저에서 승인이 필요하다
#   jw.sh code                                  새 기기 확인 번호
#   jw.sh demo                                  열람 전용 데모 계정(demo, demo). 가상 자료 서버에서만 만든다
#   jw.sh faces on | off                        얼굴 인식 켜기와 끄기. 처음 켤 때 모델(약 260MB)을 내려받는다
#   jw.sh update                                백업한 뒤 새 버전 설치. 실패하면 이전 버전과 자료로 돌아간다
#   jw.sh backup | status | stop | start
#   jw.sh pack <파일>                           서버를 멈추고 모든 자료를 암호가 걸린 파일 하나로 만든다
#   jw.sh unpack <파일>                         새 맥에서 그 파일로 서버를 다시 만든다
# macOS의 기본 bash(3.2)에서 동작해야 한다.
set -Eeuo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
export PATH="${HOMEBREW_PREFIX:-/opt/homebrew}/bin:$PATH"
export JW_NAME="${JW_NAME:-juniorworship}"
export JW_HOME="${JW_HOME:-$HOME/JuniorWorshipServer}"
export JW_BACKUPS="${JW_BACKUPS:-$JW_HOME/backups}"
JW_USER="$(id -u):$(id -g)"
export JW_USER
IMAGE=juniorworship:local
TUNNEL="$JW_HOME/tunnel"

say() { printf '\n▶ %s\n' "$*"; }
fail() { echo "$*" >&2; exit 1; }
value() { sed -n "s/^$1=//p" "$JW_HOME/settings.env" | tail -1; }

compose() {
  local profile=""
  if [ -e "$TUNNEL/config.yml" ]; then profile=tunnel; fi
  COMPOSE_PROFILES="$profile" docker compose --project-directory "$HERE" -f "$HERE/compose.yaml" "$@"
}
one() { compose run --rm --no-deps -T worker "$@"; } # 모든 설정과 백업이 있는 자리에서 명령 하나를 실행
sql() { compose exec -T db psql -U postgres -d postgres -v ON_ERROR_STOP=1 -qtAc "$1"; }
installed() { [ -e "$JW_HOME/settings.env" ] || fail "설치된 서버가 없습니다: $JW_HOME"; }

engine() { # Docker 준비. 이미 실행 중이면 그대로 쓴다.
  if docker compose version >/dev/null 2>&1 && docker info >/dev/null 2>&1; then return; fi
  command -v brew >/dev/null || fail "Homebrew가 필요합니다. https://brew.sh 의 안내대로 설치한 뒤 다시 실행해 주세요."
  say "Docker 설치"
  local tool
  for tool in colima docker docker-compose docker-buildx; do brew list "$tool" >/dev/null 2>&1 || brew install "$tool"; done
  mkdir -p "$HOME/.docker/cli-plugins"
  for tool in docker-compose docker-buildx; do ln -sfn "$(brew --prefix)/opt/$tool/bin/$tool" "$HOME/.docker/cli-plugins/$tool"; done
  if ! docker info >/dev/null 2>&1; then
    # 맥에 여는 포트가 없다. 가상 머신에는 홈 폴더 대신 서버의 폴더만 보인다.
    mkdir -p "$JW_HOME" "$JW_BACKUPS"
    local seen=(--mount "$JW_HOME:w")
    case "$JW_BACKUPS/" in "$JW_HOME"/*) ;; *) seen+=(--mount "$JW_BACKUPS:w") ;; esac
    colima start --cpu 4 --memory 4 --disk 60 --vm-type vz --mount-type virtiofs --port-forwarder none "${seen[@]}"
    # 맥에 로그인하면 저절로 다시 켜지게 한다.
    colima stop
    brew services start colima
    for _ in $(seq 90); do if docker info >/dev/null 2>&1; then break; fi; sleep 2; done
  fi
  docker info >/dev/null || fail "Docker가 시작되지 않았습니다."
}

folders() {
  mkdir -p "$JW_HOME/data" "$JW_HOME/models" "$TUNNEL"
  chmod 700 "$JW_HOME"
  empty_env
  if [ "$JW_BACKUPS" = "$JW_HOME/backups" ]; then mkdir -p "$JW_BACKUPS"; fi
  [ -d "$JW_BACKUPS" ] || fail "백업 폴더를 찾을 수 없습니다: $JW_BACKUPS"
}

empty_env() { (umask 077; touch "$JW_HOME/app.env" "$JW_HOME/album.env"); } # compose는 지금 켜지 않는 서비스의 설정 파일도 찾는다.

fence() { # 컨테이너에서 이 맥의 내부 프로그램으로 가는 길을 막고, 막혔는지 확인한다.
  if [ "$(docker context show)" != colima ]; then
    if [ "$(uname)" = Darwin ]; then fail "colima에서만 실행할 수 있습니다. docker context use colima를 실행한 뒤 다시 시도해 주세요."; fi
    return 0
  fi
  colima ssh -- sudo sh -s < "$HERE/fence.sh" || return 1
  one python -m app.fenced || return 1
}

start() {
  local door
  mkdir -p "$JW_HOME/data/photos" # 없으면 Docker가 주인이 다른 폴더를 만든다.
  empty_env
  compose up -d --wait db || return 1
  for door in app album; do # 밖에서 접속하는 두 서버가 받을 설정
    (umask 077; one python -m app.doors "$door" > "$JW_HOME/$door.env.new") || return 1
    mv "$JW_HOME/$door.env.new" "$JW_HOME/$door.env"
  done
  fence || return 1
  compose up -d --wait --wait-timeout 180 --remove-orphans
}

disk_locked() { # demo|real. 맥을 도난당해도 자료를 읽지 못하게 디스크가 암호화되어 있어야 한다.
  command -v fdesetup >/dev/null || return 0
  if fdesetup status | grep -q "FileVault is On"; then return 0; fi
  if [ "$1" = real ]; then fail "디스크 암호화가 꺼져 있습니다. 시스템 설정의 개인정보 보호 및 보안에서 FileVault를 켠 뒤 다시 실행해 주세요."; fi
  echo "주의: FileVault가 꺼져 있습니다. 실제 자료를 넣기 전에 켜야 합니다."
}

setup() { # demo|real, 주소, 신청 화면 주소
  local kind="${1:-}" app_url="${2:-}" public_url="${3:-}" password photos=off plan
  case "$kind" in demo) photos=demo ;; real) ;; *) fail "setup demo 또는 setup real로 실행해 주세요." ;; esac
  case "$app_url" in https://*) ;; *) fail "https로 시작하는 주소가 필요합니다." ;; esac
  [ ! -e "$JW_HOME/settings.env" ] || fail "이미 설치되어 있습니다. 새 버전은 update로 설치합니다."
  if [ "$kind" = real ]; then
    local where
    read -rp "실제 학생 정보는 교회 안의 맥에만 보관합니다. 이 맥이 교회의 맥이면 '교회'를 입력해 주세요: " where
    [ "$where" = 교회 ] || fail "설치하지 않았습니다."
  fi
  disk_locked "$kind"
  engine
  say "이미지 만들기 (처음에는 5분 정도)"
  compose build --quiet app
  say "설정"
  folders
  password="$(openssl rand -hex 24)"
  (umask 077
    echo "POSTGRES_PASSWORD=$password" > "$JW_HOME/database.env"
    cat > "$JW_HOME/settings.env" <<ENV
# 이 서버의 설정과 비밀번호. 저장소에 올리지 않는다.
DATABASE_URL=postgresql://postgres:$password@db/juniorworship
DATA_DIR=/jw/data
MODEL_DIR=/jw/models
BACKUP_DIR=/jw/backups
DEMO_DRIVE_DIR=/jw/data/demo-drive
FACE_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
PHOTO_SOURCE=$photos
FACE_ENGINE=off
SECURE_COOKIES=1
ACCESS=anywhere
APP_URL=$app_url
PUBLIC_URL=$public_url
TABLET_PIN=
UPDATER_PORT=0
ENV
    if [ "$kind" = demo ]; then echo "DEMO_PASSWORD=$(openssl rand -hex 16)" >> "$JW_HOME/settings.env"; fi
  )
  say "자료"
  compose up -d --wait db
  if [ "$kind" = demo ]; then
    one env FACE_ENGINE=demo python -m demo.seed
  else
    compose run --rm --no-deps worker python -m app.create_admin
    for plan in "$REPO"/backend/plans/*.json; do one python -m app.plan "plans/$(basename "$plan")"; done
  fi
  start
  if [ "$kind" = demo ]; then echo "아이디는 demo, 비밀번호는 $JW_HOME/settings.env의 DEMO_PASSWORD 값입니다."; fi
  say "설치 완료. 인터넷에 열려면 jw.sh tunnel을 실행해 주세요."
}

faces() { # on|off
  local engine now
  installed
  case "${1:-}" in on) engine=opencv ;; off) engine=off ;; *) fail "faces on 또는 faces off로 실행해 주세요." ;; esac
  if [ "$engine" = opencv ]; then
    say "얼굴 모델 준비 (처음에는 약 260MB)"
    # 모델 폴더는 평소에 읽기만 한다. 받는 이 명령에서만 쓸 수 있게 연다.
    compose run --rm --no-deps -T -v "$JW_HOME/models:/jw/new-models" worker python -m app.install models /jw/new-models
  fi
  now="$(value FACE_ENGINE)"
  face_engine "$engine"
  if ! start; then
    face_engine "${now:-off}"
    start || true
    fail "서버가 시작되지 않아 얼굴 인식 설정을 되돌렸습니다."
  fi
  if [ "$engine" = opencv ]; then echo "얼굴 인식을 켰습니다."; else echo "얼굴 인식을 껐습니다. 등록한 얼굴은 그대로 있습니다."; fi
}

face_engine() { # settings.env의 값 하나만 바꾼다.
  local engine="$1"
  (umask 077; { grep -v '^FACE_ENGINE=' "$JW_HOME/settings.env"; echo "FACE_ENGINE=$engine"; } > "$JW_HOME/settings.env.new")
  mv "$JW_HOME/settings.env.new" "$JW_HOME/settings.env"
}

cloudflare() { # cloudflared의 관리 명령. 도메인의 승인 정보는 실행 중인 서버에 넣지 않는다.
  docker run --rm --user "$JW_USER" -e HOME=/work -e TUNNEL_ORIGIN_CERT=/work/.cloudflared/cert.pem \
    -v "$JW_HOME/cloudflare:/work/.cloudflared" "$(sed -n 's/^ *image: \(cloudflare.*\)$/\1/p' "$HERE/compose.yaml")" "$@"
}

tunnel() {
  local name app_host public_host id host
  installed
  name="$JW_NAME-$(hostname -s | tr '[:upper:]' '[:lower:]')"
  app_host="$(value APP_URL | sed 's|^https://||')"
  public_host="$(value PUBLIC_URL | sed 's|^https://||')"
  mkdir -p "$JW_HOME/cloudflare" "$TUNNEL"
  chmod 700 "$JW_HOME/cloudflare" "$TUNNEL"
  if [ ! -e "$JW_HOME/cloudflare/cert.pem" ]; then
    say "브라우저에서 아래 주소를 열고, 도메인을 선택한 뒤 '승인(Authorize)'을 눌러 주세요"
    cloudflare tunnel login
  fi
  if [ ! -e "$TUNNEL/credentials.json" ]; then
    (umask 077; cloudflare tunnel create --credentials-file /work/.cloudflared/credentials.json "$name")
    mv "$JW_HOME/cloudflare/credentials.json" "$TUNNEL/credentials.json"
    chmod 600 "$TUNNEL/credentials.json"
  fi
  id="$(sed -n 's/.*"TunnelID":"\([^"]*\)".*/\1/p' "$TUNNEL/credentials.json")"
  [ -n "$id" ] || fail "터널 정보를 읽지 못했습니다."
  {
    echo "tunnel: $id"
    echo "credentials-file: /etc/cloudflared/credentials.json"
    echo "ingress:"
    echo "  - { hostname: $app_host, service: \"http://app:8000\" }"
    if [ -n "$public_host" ]; then echo "  - { hostname: $public_host, service: \"http://album:8001\" }"; fi
    echo "  - { service: \"http_status:404\" }"
  } > "$TUNNEL/config.yml"
  start
  say "주소를 이 서버로 연결"
  for host in $app_host $public_host; do cloudflare tunnel route dns --overwrite-dns "$id" "$host"; done
  # 도메인 전체를 바꿀 수 있는 승인 정보는 남겨 두지 않는다. 서버를 여는 데는 터널의 정보만 필요하다.
  rm -f "${JW_HOME:?}/cloudflare/cert.pem"
  for _ in $(seq 20); do
    if curl -fsS -o /dev/null --max-time 10 "https://$app_host/api/church" 2>/dev/null; then echo "열렸습니다: https://$app_host"; return; fi
    sleep 3
  done
  fail "연결했지만 주소가 아직 열리지 않습니다. 몇 분 뒤 다시 확인해 주세요."
}

newest() { # 가장 최근 백업의 이름
  find "$JW_BACKUPS" -maxdepth 1 -type d -name '20*' ! -name '*.partial' -exec basename {} \; | sort | tail -1
}

load() { one python -m app.backup restore "/jw/backups/$1" --database-only; } # 백업 → 비어 있는 데이터베이스

update() {
  local before
  installed
  [ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || fail "프로그램 파일이 수정되어 있어 업데이트할 수 없습니다."
  before="$(git -C "$REPO" rev-parse HEAD)"
  git -C "$REPO" pull --ff-only --quiet
  if [ "$before" = "$(git -C "$REPO" rev-parse HEAD)" ]; then echo "이미 최신 버전입니다."; return; fi
  docker tag "$IMAGE" juniorworship:before
  # 규칙이 바뀌었으면 만들기 전에 적용한다. 만드는 동안에도 새 라이브러리를 인터넷에서 받아야 한다.
  if ! fence; then
    back "$before"
    fail "차단 규칙을 적용하지 못해 업데이트하지 않았습니다. 이전 버전으로 계속 실행합니다."
  fi
  say "새 버전 만들기"
  if ! compose build --quiet app; then
    back "$before"
    fail "새 버전을 만들지 못했습니다. 이전 버전으로 계속 실행합니다."
  fi
  exec "$HERE/jw.sh" swap "$before" # 여기부터는 새 버전의 명령으로 진행한다. 구성 파일과 명령의 버전이 같아야 한다.
}

swap() { # 이전 커밋. update가 새 버전을 만든 뒤에 부른다.
  local before="$1" made
  installed
  empty_env # 이 파일이 없던 버전에서 넘어올 때
  say "앱을 멈추고 백업"
  compose stop app album worker
  # 새 버전에서 네트워크나 데이터베이스의 구성이 바뀌었으면 먼저 옮긴다.
  if ! compose up -d --wait db || ! one python -m app.backup run >/dev/null; then
    back "$before"
    fail "백업하지 못해 업데이트하지 않았습니다. 이전 버전으로 다시 시작했습니다."
  fi
  made="$(newest)"
  say "새 버전 시작"
  if start; then echo "업데이트했습니다."; return; fi
  say "이전 버전과 자료로 돌아가기"
  if ! undo "$made" "$before"; then
    # 여기서 앱을 다시 켜면 비어 있거나 덜 돌아온 자료로 열릴 수 있어 멈춘 채로 둔다.
    compose stop app album worker || true
    fail "이전 상태로 돌아가지 못해 서버를 멈췄습니다. 자료는 백업 $JW_BACKUPS/$made 와 failed_로 시작하는 데이터베이스에 그대로 있습니다. 위의 오류를 확인해 주세요."
  fi
  fail "새 버전이 시작되지 않아 이전 버전과 자료로 돌아갔습니다."
}

undo() { # 백업 이름, 이전 커밋. 한 단계라도 실패하면 멈춘다.
  compose stop app album worker &&
    sql "alter database juniorworship rename to failed_$(date +%y%m%d%H%M%S)" &&
    sql "create database juniorworship" &&
    docker tag juniorworship:before "$IMAGE" &&
    load "$1" &&
    back "$2"
}

back() { # 이전 커밋
  git -C "$REPO" reset --quiet --hard "$1" && docker tag juniorworship:before "$IMAGE" && "$HERE/jw.sh" start # 돌아온 버전의 명령으로 켠다.
}

checksum() { openssl dgst -sha256 -r "$1" | cut -c1-16; }

pack() {
  local target="${1:-}" made again
  installed
  [ -n "$target" ] || fail "만들 파일의 이름을 적어 주세요."
  [ ! -e "$target" ] || fail "이미 있는 파일입니다: $target"
  read -rsp "새 맥에서 입력할 암호 (12자 이상): " JW_PACK && echo
  [ "${#JW_PACK}" -ge 12 ] || fail "12자 이상의 암호가 필요합니다."
  read -rsp "한 번 더: " again && echo
  [ "$JW_PACK" = "$again" ] || fail "두 암호가 다릅니다."
  export JW_PACK
  say "서버를 멈추고 백업"
  compose stop
  compose up -d --wait db
  one python -m app.backup run >/dev/null
  made="$(newest)"
  say "파일 만들기"
  # 사진은 data에 그대로 있으므로 백업에서는 데이터베이스만 넣는다. 도메인을 바꿀 수 있는 Cloudflare 승인 정보는 넣지 않는다.
  if ! (umask 077; tar -C "$JW_HOME" -czf - settings.env database.env data models tunnel \
      -C "$JW_BACKUPS/$made" database.dump | openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass env:JW_PACK -out "$target"); then
    fail "파일을 만들지 못했습니다. 만들다 만 파일은 삭제해 주세요: $target. 이 맥의 서버는 jw.sh start로 다시 시작합니다."
  fi
  compose stop
  echo "만들었습니다: $target (확인값 $(checksum "$target"))"
  echo "이 파일에는 모든 자료와 비밀번호가 들어 있습니다. 새 맥에서 확인값이 같은지 보고, 옮긴 뒤에는 삭제해 주세요."
  echo "같은 주소를 두 맥에서 함께 열지 않도록 이 맥의 서버는 멈춘 상태입니다. 다시 쓰려면 jw.sh start를 실행합니다."
}

unpack() {
  local source="${1:-}" made
  [ -f "$source" ] || fail "옮길 파일을 찾을 수 없습니다: $source"
  [ ! -e "$JW_HOME" ] || fail "이미 폴더가 있습니다: $JW_HOME"
  engine
  if docker volume inspect "${JW_NAME}_db" >/dev/null 2>&1; then fail "이전 데이터베이스가 남아 있습니다: ${JW_NAME}_db"; fi
  echo "확인값: $(checksum "$source"). 만들 때 나온 값과 다르면 Ctrl+C로 멈춰 주세요."
  read -rsp "만들 때 정한 암호: " JW_PACK && echo
  export JW_PACK
  say "자료 풀기"
  folders
  if ! openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass env:JW_PACK -in "$source" | tar -C "$JW_HOME" -xzf -; then
    fail "파일을 풀지 못했습니다. $JW_HOME 폴더를 삭제하고, 암호를 확인해 다시 실행해 주세요."
  fi
  say "이미지 만들기 (처음에는 5분 정도)"
  compose build --quiet app
  made="$(TZ=Asia/Seoul date +%Y-%m-%d_%H%M%S)"
  mkdir -p "$JW_BACKUPS/$made/photos"
  mv "$JW_HOME/database.dump" "$JW_BACKUPS/$made/database.dump"
  compose up -d --wait db
  load "$made"
  start
  say "옮기기 완료"
}

main() { # 실행 중에 업데이트로 이 파일이 바뀌어도 안전하도록 전체를 먼저 읽는다.
  local command="${1:-}"
  [ $# = 0 ] || shift
  case "$command" in
    setup | tunnel | faces | update | swap | pack | unpack) "$command" "$@" ;;
    code) installed; one python -m app.create_admin code ;;
    demo) installed; one python -m app.create_admin demo ;;
    backup) installed; one python -m app.backup run ;;
    start) installed; start ;;
    stop) installed; compose stop ;;
    status) installed; compose ps --all --format 'table {{.Service}}\t{{.Status}}' ;;
    *) sed -n '2,14s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"; exit 1 ;;
  esac
}

main "$@"
exit
