# 실행 안내

교사가 구글 드라이브의 날짜 폴더에 사진을 올리면, 맥미니가 5분마다 가져와 얼굴로 분류합니다.

## 폴더 이름

| 구분 | 형식 | 예 |
| --- | --- | --- |
| 주일 | 날짜 6자리 | `261220` |
| 특별활동 | 날짜 6자리, 밑줄, 활동 이름 | `261223_달란트시장` |

다가오는 주일 폴더는 앱이 자동으로 만듭니다. 이름이 형식과 다른 폴더는 '올리기' 화면에 이유와 함께 표시됩니다.

## 가상 자료로 실행

PostgreSQL, [uv](https://docs.astral.sh/uv/), Node.js가 필요합니다. `jw_demo`라는 빈 데이터베이스를 먼저 만듭니다.

```bash
cd frontend && npm ci && npm run build && cd ../backend
export DATABASE_URL=postgresql://localhost/jw_demo
export FACE_KEY=$(uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
export PHOTO_SOURCE=demo FACE_ENGINE=demo SECURE_COOKIES=0
uv run python -m demo.seed
uv run uvicorn --factory app.main:build
```

주소는 `http://localhost:8000`입니다. 비밀번호 `demo-password`로 로그인합니다.

| 아이디 | 역할 |
| --- | --- |
| `demo` | 관리자 |
| `demo2` | 1반 담임. 다른 역할 없음 |
| `demo3` | 2반 담임, 교역자, 행사, 방송 |

| 이동 | 방법 |
| --- | --- |
| 선생님 화면에서 태블릿 화면으로 | 왼쪽 메뉴의 '태블릿 화면' |
| 태블릿 화면에서 선생님 화면으로 | 왼쪽 위 화살표를 누르고 태블릿 공용 비밀번호 입력. 정하지 않았으면 선생님 본인의 비밀번호 입력 |
| 교회에 두는 태블릿 | `/tablet.html`을 열고 등록 번호 입력 |

태블릿 화면을 열면 그 브라우저의 모든 탭에서 교사 기능이 잠깁니다. 학생이 쓰는 태블릿의 브라우저에는 교사 비밀번호를 저장하지 않습니다.

보호자 앨범은 다른 터미널에서 같은 환경 변수로 `uv run uvicorn --factory app.main:build_public --port 8001`을 실행해서 확인합니다.

## 개발 서버 (Hanbyul의 맥미니)

가상 자료만 담아 맥에서 계속 실행합니다. 저장소를 홈 폴더 바로 아래에 받고 `deploy/dev-server.sh`를 실행합니다. Homebrew가 필요하고 관리자 암호는 묻지 않습니다.

- **AI 열쇠:** 설정의 '기능과 연결'에서 Gemini 열쇠를 등록합니다. `settings.env`에 넣은 `GEMINI_API_KEY`도 사용됩니다.
- **새 코드 적용:** `git pull` 후 `deploy/dev-server.sh`를 다시 실행합니다. 자료는 유지됩니다.
- **비밀번호:** `~/JuniorWorshipDev/settings.env`의 `DEMO_PASSWORD` 값입니다. 아이디는 `demo`입니다.
- **외부 신청 주소:** `PUBLIC_URL`이 없으면 `http://<맥 이름>.local:8001`을 자동으로 추가합니다. 맥의 이름이 바뀌면 이 값도 고칩니다.
- **접속 범위:** 같은 와이파이의 기기입니다. 주소가 `http`라서 다른 기기에서는 카메라를 사용할 수 없습니다. 확인 번호는 묻지 않습니다. 이 서버의 포트는 공유기에서 밖으로 열지 않습니다.
- **재시동 후:** 맥에 로그인하면 자동으로 시작합니다.
- **중지:** `launchctl bootout gui/$(id -u)/kr.juniorworship.dev.app`처럼 `app`, `album`, `worker`를 각각 중지합니다.

개발 서버의 자료는 가상이므로 교회 맥미니로 옮기지 않습니다. 교회에서는 아래의 '맥미니 설치'를 새로 진행합니다.

## 교회 태블릿 등록

1. 관리자가 '설정, 태블릿'에서 놓을 곳의 이름을 적고 등록 번호를 만듭니다.
2. 태블릿에서 교회 앱 주소 뒤에 `/tablet.html`을 붙여 엽니다.
3. 브라우저의 공유 메뉴에서 홈 화면에 추가합니다.
4. 홈 화면의 아이콘으로 다시 열고 등록 번호를 입력합니다. 번호는 10분 동안 유효합니다.

분실하면 같은 화면에서 연결을 해제합니다. 출석과 달란트 기록은 유지됩니다.

### 태블릿 공용 비밀번호

태블릿 화면에서 선생님 화면으로 돌아올 때, 태블릿의 '선생님용 인원 확인'과 '선생님용 완료 기록'을 열 때 입력하는 숫자입니다. 관리자가 '설정, 태블릿'에서 정하고 바꿉니다.

- **길이:** 숫자 4~8자리입니다. 네 자리는 추측하기 쉬워 6자리 이상을 권장합니다.
- **사용 범위:** 선생님이 먼저 연 기기에서만 동작합니다. 로그인에는 사용할 수 없습니다.
- **잠금:** 한 기기에서 5번 틀리면 10분 동안 잠기고 관리자의 할 일에 표시됩니다. 잠긴 동안에는 선생님 본인의 비밀번호로 돌아옵니다.
- **첫 값:** 설치할 때 정하려면 `settings.env`의 `TABLET_PIN`에 적습니다. 화면에서 한 번 정하면 화면의 값이 우선합니다.

## 반과 담임, 아이 문서

로그인한 모든 선생님이 모든 아이의 문서, 안전 카드, 결석 돌봄, 사고 기록을 봅니다. 문서의 수정은 그 반의 담임, 교역자, 관리자만 가능합니다. 업데이트한 뒤 먼저 '설정, 반과 담임'에서 반을 만들고 담임을 선택합니다. 학생의 반은 아이 문서의 이름 아래에서 정합니다.

### 열람 기록

아이의 개인정보를 열면 누가, 언제, 어느 아이의 무엇을, 어느 접속 주소에서 봤는지 서버에 저장됩니다. 앱의 화면에서는 볼 수 없고, 고치거나 지울 수 없습니다. 백업에도 포함됩니다. 앱에서 이전 백업으로 복원해도 그 뒤의 기록은 남습니다.

이름이 없는 사진 목록과 작은 사진, 드라이브의 파일은 누가 언제 열었는지만 남습니다.

서버로 쓰는 맥의 `backend` 폴더에서 다음 명령으로 확인합니다. 조건이 없으면 최근 7일의 기록이 나옵니다.

```bash
uv run --env-file ~/JuniorWorship/settings.env python -m app.access_report --from 2026-12-01 --to 2026-12-31
uv run --env-file ~/JuniorWorship/settings.env python -m app.access_report --teacher 김가상
uv run --env-file ~/JuniorWorship/settings.env python -m app.access_report --child "가상 노을"
```

결과에는 아이의 이름이 나옵니다. 파일로 저장했으면 확인 후 삭제합니다.

## Docker 서버 (pinah.win, 교회 맥미니로 이전)

병원 맥미니가 임시 서버이고, 나중에 교회 맥미니로 옮깁니다. 두 맥 모두 `deploy/docker/jw.sh` 하나로 설치하고 관리합니다. 맥의 포트는 열지 않으며, 인터넷에서는 Cloudflare Tunnel로만 들어옵니다. 설정, 비밀번호, 자료, 백업은 `~/JuniorWorshipServer`에 있습니다.

### 가상 자료로 공개 (병원 맥미니)

1. 저장소를 별도 폴더에 받습니다. 개발 서버의 폴더(`~/JuniorWorshipApplication`)와 함께 쓰지 않습니다.
2. `deploy/docker/jw.sh setup demo https://pinah.win https://album.pinah.win`을 실행합니다. Docker(colima)가 없으면 함께 설치합니다.
3. `deploy/docker/jw.sh tunnel`을 실행합니다. 나온 주소를 브라우저에서 열고, 도메인을 선택한 뒤 승인합니다.
4. `deploy/docker/jw.sh code`로 첫 기기의 확인 번호를 만듭니다. 비밀번호는 `settings.env`의 `DEMO_PASSWORD`입니다.
5. 다른 사람에게 보여 줄 열람 전용 계정은 관리자를 따로 만든 뒤 `deploy/docker/jw.sh demo`로 만듭니다. 아이디와 비밀번호는 모두 `demo`입니다. 관리자였던 `demo` 계정은 일반 선생님으로 바뀌고 이전 로그인이 끊깁니다.

병원 맥미니에는 가상 자료만 넣고 얼굴 기능은 끈 상태로 설치합니다. Hanbyul의 확인을 받아 `jw.sh faces on`으로 켠 경우에도 실제 학생의 얼굴은 등록하지 않습니다. 학생 정보는 교회 안에만 보관하므로 `setup real`은 교회 맥미니에서만 실행합니다.

### 관리

| 명령 | 하는 일 |
| --- | --- |
| `jw.sh status` | 실행 상태 확인 |
| `jw.sh update` | 백업 후 새 버전 설치. 시작에 실패하면 이전 버전과 자료로 복귀 |
| `jw.sh backup` | 즉시 백업. 매일 새벽에도 자동으로 백업 |
| `jw.sh stop`, `jw.sh start` | 중지와 시작 |
| `jw.sh faces on`, `jw.sh faces off` | 얼굴 인식 켜기와 끄기. 처음 켤 때 모델(약 260MB)을 내려받음. 시작에 실패하면 이전 설정으로 복귀 |

- `settings.env`를 고친 뒤에는 `jw.sh start`를 실행합니다. 업무 서버와 외부 신청 화면이 받을 `app.env`와 `album.env`를 새로 만듭니다. 두 파일은 직접 고치지 않습니다.
- 데이터베이스의 최고 권한과 백업 폴더는 인터넷에서 접속할 수 없는 작업 처리기(worker)에만 있습니다.
- `app.env`가 없는 이전 버전은 한 번만 다르게 업데이트합니다. `git rev-parse HEAD`로 이전 커밋을 적어 두고, `git pull --ff-only`, `docker tag juniorworship:local juniorworship:before`, `docker build -t juniorworship:local -f deploy/docker/Dockerfile .`, `jw.sh swap <이전 커밋>`을 차례로 실행합니다. 백업과 실패 시 복귀는 같습니다. 다음부터는 `jw.sh update`를 사용합니다.
- 컨테이너는 이 맥의 내부 프로그램과 같은 네트워크의 다른 기기에 접속할 수 없습니다. `jw.sh start`가 colima 안에 규칙(`fence.sh`)을 넣고 확인합니다. 막히지 않으면 서버를 시작하지 않습니다. `jw.sh update`도 새 버전을 만들기 전에 규칙을 다시 적용합니다.
- 바탕 이미지는 확인값(sha256)으로 고정되어 있습니다. 매월 `docker buildx imagetools inspect 이미지이름`의 Digest로 `Dockerfile`과 `compose.yaml`을 갱신하고 시험한 뒤 업데이트합니다.
- `jw.sh tunnel`은 연결을 마치면 Cloudflare의 도메인 승인 파일(`cert.pem`)을 삭제합니다. 주소를 바꾸려고 다시 실행하면 브라우저 승인을 한 번 더 요청합니다.
- 앱의 '업데이트'와 '백업' 화면에서는 실행할 수 없고, 위 명령의 안내가 나옵니다.
- FileVault를 켠 맥은 재부팅 후 맥에 로그인해야 서버가 시작됩니다.
- colima가 맥의 53번 포트(DNS)를 엽니다. 다른 기기의 접속은 바로 끊기고 이 맥 안에서만 응답합니다(2026-12-30 병원 맥미니에서 확인).
- 처음 연결할 때 주소의 기존 DNS 기록을 바꾸지 못하면, Cloudflare의 DNS 화면에서 그 기록의 대상을 `<터널 번호>.cfargotunnel.com`으로 바꿉니다. 터널 번호는 `~/JuniorWorshipServer/tunnel/config.yml`에 있습니다.
- 업데이트에 실패하면 실패한 자료가 `failed_날짜` 데이터베이스로 남습니다. 원인을 확인한 뒤 관리자가 삭제합니다.

### 교회 맥미니로 이전

실제 운영을 새 자료로 시작하면 교회 맥미니에서 `jw.sh setup real <주소> <신청 화면 주소>`와 `jw.sh tunnel`을 실행합니다. 가상 자료는 옮기지 않습니다.

쓰던 자료를 그대로 옮길 때의 순서입니다.

1. 이전 맥에서 `jw.sh pack 이전.pack`을 실행하고 12자 이상의 암호를 정합니다. 서버가 멈추고, 자료와 비밀번호가 모두 들어 있는 암호화된 파일이 생깁니다.
2. 파일을 새 맥으로 옮기고 저장소를 받습니다.
3. 새 맥에서 `jw.sh unpack 이전.pack`을 실행합니다. 화면의 확인값이 만들 때와 같은지 확인합니다. 인터넷 주소도 함께 옮겨집니다.
4. 새 맥에서 접속을 확인한 뒤 옮긴 파일을 삭제합니다. 이전 맥의 서버는 다시 시작하지 않습니다.

실제 자료의 백업은 암호화된 외장 SSD에 둡니다. 모든 명령 앞에 `JW_BACKUPS=/Volumes/백업디스크/juniorworship`을 붙입니다. Docker에서 외장 디스크와 얼굴 모델을 쓰는 것은 시험하지 않았습니다.

## 새 친구 과정의 완료 기록

- **웹:** '아이들, 새 친구'에서 'N주차 완료'를 누르면 로그인한 선생님의 이름, 아이디, 시각을 저장합니다. 같은 화면에서 주차별 기록을 확인합니다.
- **공용 태블릿:** 교재 마지막 쪽의 '선생님용 완료 기록'에서 공용 비밀번호를 입력하고, 친구와 완료한 선생님의 이름을 선택합니다. 명단에 없는 선생님은 이름을 직접 입력합니다.
- **취소:** 마지막으로 완료한 주차만 웹에서 취소할 수 있습니다.

## 새 친구 교재 수정

교재 문구와 문제는 `backend/textbook.toml`에 있습니다. 파일 위쪽의 설명을 보고 고친 뒤 앱을 다시 시작합니다. 보기가 4개가 아니거나 정답이 1개가 아니면 앱이 시작되지 않고 이유를 표시합니다.

다른 교회는 `CHURCH_FILE`과 같은 폴더에 `textbook.toml`을 두면 그 파일이 우선 적용됩니다. 영상은 `frontend/public/videos`에 있습니다.

## 새 기능 켜기

새 기능은 모두 꺼진 상태로 설치됩니다. 관리자가 '설정, 기능과 연결, 기능'에서 켭니다.

| 기능 | 먼저 필요한 것 |
| --- | --- |
| 구글 드라이브 열람 | 구글 연결과 행사 문서 폴더 |
| QT책 신청 | 입금 계좌('운영 기준'), 외부 주소(`PUBLIC_URL`). 알림톡은 솔라피와 문구 승인 |
| 입금 알림 | '기능과 연결, 입금 알림'의 네 단계. 없으면 거래 내역 파일로 확인 |
| 예배 자막 | 방송실 맥의 도우미. 순서는 [studio/README.md](../studio/README.md) |
| 행사 신청 | 입금 계좌와 외부 주소(`PUBLIC_URL`). 드라이브 없이도 등록 가능 |
| 주니어 위키, 공과 나눔지 | 없음. AI를 켜면 초안을 대신 작성 |
| AI 설정 | Gemini 열쇠와 월 한도. 켜기 전에 확인 창의 전송 자료를 확인 |
| 결석 돌봄, 일정과 대타, 안전 카드, 주간 요약 | 반과 담임 등록 |
| 음향 도우미 | 방송실 맥의 도우미와 Mixing Station. 콘솔 모델 확인 필요 |

## 캘린더와 연간 일정표

캘린더는 켤 필요 없이 '행사' 화면의 '목록, 캘린더' 전환에서 엽니다. 새해 일정은 캘린더의 '일정표 등록'에서 엑셀 파일, 붙여 넣은 표, 그림이나 PDF로 등록합니다. 그림과 PDF는 AI를 켠 뒤에 사용할 수 있고, 구글 제미나이로 전송됩니다. 2027년 일정은 저장소에 준비되어 있습니다. 개발 서버는 `deploy/dev-server.sh`가 자동으로 등록합니다. 교회 맥미니에서는 `backend`에서 아래 명령을 한 번 실행합니다. 여러 번 실행해도 중복되지 않으며, 앱에서 지우거나 고친 일정은 그대로 둡니다.

```bash
uv run --env-file ~/JuniorWorship/settings.env python -m app.plan plans/2027.json
```

## 시험

```bash
cd backend
TEST_DATABASE_URL=postgresql://localhost/jw_test uv run pytest   # jw_test의 내용은 시험마다 삭제됨
uv run mypy
```

AI 모델은 Gemini 열쇠를 등록한 컴퓨터에서 비교합니다. 가상 자료만 보내고, 시험용 데이터베이스를 따로 만들어 쓴 뒤 삭제합니다. 요금이 나가며 기본 한도는 1달러입니다. 이 요금은 앱의 사용 금액에 포함되지 않습니다.

```bash
uv run --env-file ~/JuniorWorshipDev/settings.env python -m demo.try_ai --model gemini-3.5-flash gemini-3.5-flash-lite gemini-3.8-flash
```

## 맥미니 설치

설치 전에 필요한 준비는 다섯 가지입니다.

1. FileVault를 켭니다.
2. 외장 SSD를 'APFS (암호화됨)'으로 포맷하고 백업 폴더를 만듭니다.
3. [Homebrew](https://brew.sh)를 설치합니다.
4. 교회 앱과 보호자 앨범의 주소 두 개를 정합니다. 맥미니로 연결하는 방법은 아래 '인터넷에 연결하는 방법'에서 고릅니다.
5. 저장소를 홈 폴더 바로 아래에 내려받습니다.

그다음 `deploy/install.sh`를 실행합니다. 주소, 접속 범위, 인터넷에 연결하는 방법, 백업 폴더, 첫 관리자를 묻습니다. 끝나면 첫 관리자가 휴대폰에서 입력할 확인 번호가 나옵니다. 다시 실행해도 기존 자료와 설정은 유지됩니다.

| 프로그램 | 접속 범위 |
| --- | --- |
| 교회 앱 | 어디서나(기본값) 또는 교회 와이파이에서만 |
| 보호자 앨범 | 외부 공개. 명단과 교사 기능 없음 |
| 사진 가져오기, 알림, 백업, 업데이트, 데이터베이스 | 맥미니 안에서만(127.0.0.1) |

### 접속 범위

| 값 | 접속하는 곳 | 처음 쓰는 기기 |
| --- | --- | --- |
| `anywhere` (어디서나) | 교회와 집, 모든 인터넷 | 비밀번호와 8자리 확인 번호 |
| `church` (교회 안에서만) | 교회 와이파이 | 비밀번호만 |

바꾸려면 `~/JuniorWorship/settings.env`의 `ACCESS`를 고친 뒤 `deploy/install.sh`를 다시 실행합니다. 이 항목이 없던 버전에서 업데이트했으면 `deploy/install.sh`를 한 번 실행해 고릅니다.

어느 쪽이든 주소는 `https`만 사용합니다. `http`로 열면 `https`로 바뀝니다. 검색 로봇은 모두 거절하고, 로그인 전 화면에는 교회와 부서의 이름만 나옵니다.

### 인터넷에 연결하는 방법

설치 프로그램이 묻고 `settings.env`의 `CONNECT`에 적습니다. 둘 중 하나만 실행합니다. 바꾸려면 값을 고친 뒤 `deploy/install.sh`를 다시 실행합니다.

| | Cloudflare Tunnel (`tunnel`) | 공유기로 직접 연결 (`router`) |
| --- | --- | --- |
| 암호가 풀리는 곳 | Cloudflare의 서버와 맥미니 | 맥미니 |
| 공유기 설정 | 없음 | 80번과 443번을 맥미니로 연결 |
| 교회의 인터넷 주소 | 숨겨짐 | 공개됨 |
| 필요한 것 | Cloudflare 계정과, Cloudflare에서 관리하는 도메인 | 바뀌지 않는 인터넷 주소 또는 DDNS |
| 앞에서 실행되는 프로그램 | cloudflared | Caddy |

Tunnel에서는 화면과 학생 정보가 Cloudflare의 서버에서 잠시 풀린 상태로 지나갑니다. Hanbyul이 이 방식을 선택했습니다(D-48).

**Cloudflare Tunnel의 순서**

1. Cloudflare 화면의 'Networking, Tunnels'에서 'Create Tunnel'을 누르고 이름을 적습니다.
2. 나온 설치 명령어를 복사합니다. 명령어는 실행하지 않습니다. 실행하면 열쇠가 이 맥의 모든 계정에 보입니다.
3. `deploy/install.sh`를 실행합니다. 접속 범위는 '어디서나', 연결 방법은 'Cloudflare Tunnel'을 고르고, 열쇠를 물으면 복사한 명령어를 붙여 넣습니다.
4. 연결되었다는 안내가 나오면 Cloudflare 화면의 터널에서 'Add route', 'Published application'을 두 번 추가합니다. 교회 앱 주소는 `http://127.0.0.1:8000`, 보호자 앨범 주소는 `http://127.0.0.1:8001`입니다. 다른 주소와 포트는 추가하지 않습니다.
5. 같은 화면의 'HTTP Host Header'는 비워 둡니다. 값을 적으면 앱이 400으로 거절합니다.
6. 공유기의 80번과 443번은 닫아 둡니다.
7. `deploy/install.sh`를 한 번 더 실행합니다. '두 주소가 모두 열립니다'가 나오면 끝입니다.

열쇠는 `~/JuniorWorship/tunnel.token`에만 있습니다. 이 파일을 가진 사람은 교회 주소로 온 접속을 대신 받을 수 있습니다. 새어 나갔으면 Cloudflare 화면의 'Tunnel token'에서 'Rotate token'과 'Also disconnect existing replicas'를 고릅니다. 그다음 파일을 지우고 `deploy/install.sh`를 다시 실행합니다.

**Cloudflare 화면에서 바꾸지 않을 것과 확인할 것**

| 항목 | 상태 | 이유 |
| --- | --- | --- |
| Cache Rules의 'Eligible for cache' | 두 주소에 만들지 않음 | 앱은 학생 정보와 사진에 `no-store`를 붙임. 캐시 규칙은 이 표시를 무시할 수 있음 |
| Managed Transforms의 'Remove visitor IP headers' | 끔 | 켜면 모든 접속이 한 주소로 보여, 한 사람이 많이 틀리면 새 기기의 로그인이 함께 잠김 |
| Browser Integrity Check | 켜 둠(기본값) | 방송실 도우미나 입금 알림 휴대폰이 403을 받으면 보안 규칙의 'Skip'에 `/api/studio/`와 `/api/bank/`만 추가 |
| Rate limiting rules | 선택 사항 | 무료 요금제에서 한 개. `/api/login`에 적용하면 로그인이 몰리는 것을 맥에 닿기 전에 막음 |

근거는 Cloudflare의 [Tunnel 시작](https://developers.cloudflare.com/tunnel/get-started/), [열쇠](https://developers.cloudflare.com/tunnel/reference/tunnel-tokens/), [접속 주소](https://developers.cloudflare.com/fundamentals/reference/http-headers/), [기본 캐시](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/), [브라우저 확인](https://developers.cloudflare.com/waf/tools/browser-integrity-check/) 문서입니다. 화면의 이름은 바뀔 수 있습니다. 실제 Tunnel에서의 동작은 확인하지 않음 상태입니다.

**공유기로 직접 연결하는 순서**

1. 도메인 관리 화면에서 두 주소를 교회의 인터넷 주소로 연결합니다. Cloudflare에서 관리하는 도메인은 프록시(주황색 구름)를 끕니다. 켜면 모든 접속이 Cloudflare의 주소로 보여 로그인 잠금이 여러 사람에게 함께 걸립니다.
2. 공유기에서 80번과 443번만 맥미니로 연결합니다. 8000번, 8001번, 8002번, 5432번은 열지 않습니다.

주소의 이름은 비밀이 아닙니다. 인증서를 발급할 때 이름이 공개 기록에 남습니다. 주소를 숨기는 것으로는 보호되지 않으며, 비밀번호와 확인 번호가 지킵니다.

정전이나 재시동 후에는 맥미니에서 암호를 한 번 입력해야 서버가 시작됩니다. FileVault가 켜져 있기 때문입니다. 입력할 담당자를 미리 정합니다.

### 설치 후 확인

휴대폰의 와이파이를 끄고 차례로 확인합니다.

1. 교회 앱 주소를 엽니다. `anywhere`는 로그인 화면이 나오고, `church`는 열리지 않아야 합니다.
2. 비밀번호를 입력하면 확인 번호를 묻는지 봅니다. 바로 들어가지면 `APP_URL`과 `ACCESS`를 확인합니다.
3. 주소를 `http://`로 바꿔 열어도 `https://`로 바뀌는지 봅니다.
4. 주소 뒤에 `/robots.txt`를 붙이면 `Disallow: /`가 나오는지 봅니다.
5. `http://교회의 인터넷 주소:8000`이 열리지 않는지 봅니다.
6. 관리자의 '내 설정, 내 기기'에 내가 아는 기기만 있는지 봅니다.
7. 휴대폰으로 아이 문서 하나를 연 뒤 '열람 기록'의 명령을 실행합니다. '접속 주소'가 휴대폰의 주소인지 봅니다. `127.0.0.1`이면 접속한 사람을 구별하지 못하는 상태이므로 공개를 멈춥니다.

## 새 기기에서 로그인

처음 쓰는 기기에서는 비밀번호 다음에 8자리 확인 번호를 입력합니다. 비밀번호가 틀려도 번호를 묻습니다. 번호를 입력한 뒤 맞지 않는다는 안내가 나오면 비밀번호부터 다시 입력합니다. 받은 번호는 그대로 쓸 수 있습니다. 번호는 10분 동안 한 번만 쓸 수 있습니다. 그 기기는 90일 동안 기억하고, 쓸 때마다 기간이 늘어납니다. 14일 동안 쓰지 않으면 비밀번호를 다시 묻습니다.

| 상황 | 번호를 보는 곳 |
| --- | --- |
| 이미 로그인한 내 기기가 있음 | 그 기기에 뜬 '다른 기기에서 로그인하고 있습니다'를 누름 |
| 로그인한 내 기기가 없음 | 다른 선생님의 '내 설정, 내 기기' 또는 관리자의 '선생님과 권한' 아래쪽 '확인 번호' |
| 로그인한 선생님이 아무도 없음 | 맥미니에서 `deploy/login-code.sh` |

번호는 10분 동안 모든 선생님이 함께 씁니다. 시간이 남아 있으면 누가 눌러도 같은 번호와 남은 시간이 나옵니다. 번호만으로는 들어올 수 없고, 아이디와 비밀번호가 맞아야 합니다. 새 기기에서 로그인하면 본인과 관리자의 '홈'에 표시됩니다.

## 기기를 잃어버렸을 때

| 잃어버린 것 | 할 일 |
| --- | --- |
| 선생님의 휴대폰 | 관리자가 '선생님과 권한, 더 보기'에서 '모든 기기 로그아웃'을 누르고 비밀번호를 초기화 |
| 관리자의 휴대폰 | 다른 기기의 '내 설정, 내 기기'에서 그 기기를 로그아웃하고 비밀번호 변경. 다른 기기가 없으면 `deploy/login-code.sh`로 새 기기에 로그인한 뒤 진행 |
| 교회 태블릿 | '선생님과 권한, 태블릿'에서 연결 해제 |
| 방송실 맥 | '기능과 연결, 방송실 맥'에서 연결 해제 |
| 입금 알림 휴대폰 | '기능과 연결, 입금 알림'에서 연결 해제 |

로그아웃은 바로 적용됩니다. 휴대폰에 저장된 비밀번호가 있을 수 있으므로 비밀번호도 함께 바꿉니다. 학생 정보를 다른 사람이 봤을 가능성이 있으면 담당 교역자에게 바로 알립니다.

## 업데이트

앱의 '설정, 업데이트와 백업'에서 '지금 설치'나 '새벽 3시 예약'을 누릅니다. 터미널에서는 `deploy/update.sh`를 실행합니다. 두 방법 모두 먼저 백업하고 새 버전을 설치합니다. 새 버전이 시작되지 않으면 이전 버전과 자료로 자동 복구합니다.

## 백업과 복원

매일 새벽 3시 이후 자동으로 백업하고 14일 동안 보관합니다. 이틀 넘게 백업이 없으면 관리자의 '홈' 화면에 표시됩니다.

같은 맥에서는 '설정, 업데이트와 백업'에서 백업을 골라 복원합니다. 직전 자료를 먼저 백업한 뒤 진행합니다. 계정, 비밀번호, 로그인한 기기, 태블릿 공용 비밀번호, 열람 기록은 되돌리지 않고 지금 상태로 둡니다.

다른 맥에서 복원하는 순서입니다.

1. 백업 SSD를 연결하고 `deploy/install.sh`의 관리자 등록 단계에서 멈춥니다 (Control+C).
2. 앱을 멈추고 빈 데이터베이스를 다시 만듭니다.
3. `backend`에서 `uv run --env-file ~/JuniorWorship/settings.env python -m app.backup restore <백업 폴더>`를 실행합니다.
4. `deploy/install.sh`를 다시 실행합니다.
5. 백업 이후 동의를 철회한 학생은 앱에서 다시 철회합니다.
6. 백업 이후 잃어버린 기기나 사용을 중지한 계정은 '선생님과 권한'에서 다시 로그아웃하거나 중지합니다.

얼굴 암호화 키는 백업에 들어가지 않습니다. 키(`FACE_KEY`)를 따로 보관하지 않으면 복원 후 얼굴만 다시 등록해야 합니다.

## 카카오 로그인 연결

1. [카카오 디벨로퍼스](https://developers.kakao.com)에서 앱을 만들고 카카오 로그인을 켭니다.
2. Redirect URI에 `https://교회 앱 주소/api/kakao/callback`을 등록합니다.
3. REST API 키와 클라이언트 시크릿을 `settings.env`에 입력하고 `deploy/install.sh`를 다시 실행합니다.
4. 교사는 아이디로 한 번 로그인한 뒤 설정에서 '카카오 연결'을 누르고 비밀번호를 입력합니다.

카카오에서는 회원번호만 받습니다. 연결하지 않은 카카오 계정으로는 로그인할 수 없습니다.

## 실제 드라이브 연결

1. 구글 클라우드에서 Drive API를 켜고 서비스 계정과 JSON 키를 만듭니다.
2. 교회 드라이브에 사진 폴더를 만들고 서비스 계정 이메일을 편집자로 추가합니다.
3. 같은 폴더를 교사들에게 편집자로 공유합니다. '링크가 있는 모든 사용자' 공유는 사용하지 않습니다.
4. JSON 키를 맥미니의 `~/JuniorWorship/google.json`에 저장합니다.
5. `~/JuniorWorship/settings.env`에 폴더 주소를 입력하고 `PHOTO_SOURCE`를 `google`로 바꿉니다.
6. `deploy/install.sh`를 다시 실행하면 새 설정이 적용됩니다.

## 환경 변수

설치 프로그램이 `~/JuniorWorship/settings.env`에 대부분 만듭니다. 이 파일은 저장소에 올리지 않습니다.

| 환경 변수 | 값 |
| --- | --- |
| `DATABASE_URL` | PostgreSQL 주소 |
| `FACE_KEY` | 얼굴 정보 암호화 키. 분실하면 얼굴을 다시 등록해야 함. 값을 바꾸면 업무 서버와 외부 공개 서버를 모두 다시 시작해야 함 |
| `PHOTO_SOURCE` | `google` |
| `GOOGLE_KEY_FILE` | 서비스 계정 JSON 파일 경로 |
| `GOOGLE_FOLDER_ID` | 사진 폴더 주소의 마지막 부분 |
| `GOOGLE_EVENT_FOLDER_ID` | 행사 문서 폴더 주소의 마지막 부분. 사진 폴더와 따로 만들어 공유 |
| `APP_URL` | 교회 앱 주소. 예: `https://app.example.kr`. 앱은 이 주소로 온 요청에만 답함 |
| `ACCESS` | 접속 범위. `anywhere`(기본값) 또는 `church` |
| `CONNECT` | 인터넷에 연결하는 방법. `tunnel` 또는 `router`. `church`에서는 `router`만 가능 |
| `BACKUP_DIR` | 암호화한 외장 SSD 안의 백업 폴더 |
| `KAKAO_KEY`, `KAKAO_SECRET` | 카카오 로그인의 REST API 키와 클라이언트 시크릿 |
| `PUBLIC_URL` | 보호자 앨범의 외부 주소. 예: `https://album.example.kr` |
| `SOLAPI_KEY`, `SOLAPI_SECRET` | 솔라피 API 키. 카카오 채널과 템플릿은 `backend/church.toml`의 `[alerts]`에 입력 |
| `GEMINI_API_KEY` | Gemini API 열쇠. 화면에서 등록한 값이 우선 |
| `TABLET_PIN` | 태블릿 공용 비밀번호의 첫 값. 숫자 4~8자리. 화면에서 정한 값이 우선 |
| `CHURCH_FILE` | 다른 교회의 설정 파일 경로. 기본값은 `backend/church.toml` |
| `FACE_ENGINE` | `opencv`. 얼굴 분류를 끄려면 `off` |

## 얼굴 모델

설치 프로그램이 모델 두 개를 `~/JuniorWorship/models/`에 내려받습니다. 개발용 실행에서는 `backend`에서 `uv run python -m app.install models models`를 실행합니다.

| 역할 | 출처 |
| --- | --- |
| 얼굴 검출 | [OpenCV YuNet](https://huggingface.co/opencv/face_detection_yunet) |
| 얼굴 식별 | [fal AuraFace-v1](https://huggingface.co/fal/AuraFace-v1)의 `glintr100.onnx` (261MB) |

그다음 `FACE_ENGINE=opencv`로 실행합니다. 가상 자료(`demo.seed`)와 함께 사용하면 가상 학생의 얼굴은 비어 있습니다. 아이 문서의 '얼굴 촬영'에서 카메라로 본인 얼굴을 등록해서 시험합니다. 카메라는 https 주소나 localhost에서만 열립니다.

카메라는 HTTPS 주소 또는 같은 컴퓨터의 `http://localhost:8000`에서만 동작합니다.

분류 기준값은 `backend/church.toml`의 `[faces]`에서 조정합니다. 실제 얼굴에서의 정확도는 확인하지 않음 상태입니다.
