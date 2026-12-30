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

주소는 `http://localhost:8000`입니다. 아이디 `demo`(관리자), `demo2`(1반 담임), `demo3`(2반 담임), 비밀번호 `demo-password`로 로그인합니다.

| 이동 | 방법 |
| --- | --- |
| 업무 화면에서 학생용 화면으로 | 왼쪽 메뉴의 '태블릿 화면' |
| 학생용 화면에서 업무 화면으로 | 왼쪽 위 화살표를 누르고 선생님 비밀번호 입력 |
| 교회에 두는 태블릿 | `/tablet.html`을 열고 등록 번호 입력 |

학생용 화면을 열면 그 브라우저의 모든 탭에서 교사 기능이 잠깁니다. 학생이 쓰는 태블릿의 브라우저에는 교사 비밀번호를 저장하지 않습니다.

보호자 앨범은 다른 터미널에서 같은 환경 변수로 `uv run uvicorn --factory app.main:build_public --port 8001`을 실행해서 확인합니다.

## 개발 서버 (Hanbyul의 맥미니)

가상 자료만 담아 맥에서 계속 실행합니다. 저장소를 홈 폴더 바로 아래에 받고 `deploy/dev-server.sh`를 실행합니다. Homebrew가 필요하고 관리자 암호는 묻지 않습니다.

- **AI 열쇠:** 설정의 '기능과 연결'에서 Gemini 열쇠를 등록합니다. `settings.env`에 넣은 `GEMINI_API_KEY`도 사용됩니다.
- **새 코드 적용:** `git pull` 후 `deploy/dev-server.sh`를 다시 실행합니다. 자료는 유지됩니다.
- **비밀번호:** `~/JuniorWorshipDev/settings.env`의 `DEMO_PASSWORD` 값입니다. 아이디는 `demo`입니다.
- **외부 신청 주소:** `PUBLIC_URL`이 없으면 `http://<맥 이름>.local:8001`을 자동으로 추가합니다. 맥의 이름이 바뀌면 이 값도 고칩니다.
- **접속 범위:** 같은 와이파이의 기기입니다. 주소가 `http`라서 다른 기기에서는 카메라를 사용할 수 없습니다.
- **재시동 후:** 맥에 로그인하면 자동으로 시작합니다.
- **중지:** `launchctl bootout gui/$(id -u)/kr.juniorworship.dev.app`처럼 `app`, `album`, `worker`를 각각 중지합니다.

개발 서버의 자료는 가상이므로 교회 맥미니로 옮기지 않습니다. 교회에서는 아래의 '맥미니 설치'를 새로 진행합니다.

## 교회 태블릿 등록

1. 관리자가 '설정, 태블릿'에서 놓을 곳의 이름을 적고 등록 번호를 만듭니다.
2. 태블릿에서 교회 앱 주소 뒤에 `/tablet.html`을 붙여 엽니다.
3. 브라우저의 공유 메뉴에서 홈 화면에 추가합니다.
4. 홈 화면의 아이콘으로 다시 열고 등록 번호를 입력합니다. 번호는 10분 동안 유효합니다.

분실하면 같은 화면에서 연결을 해제합니다. 출석과 달란트 기록은 유지됩니다.

## 반과 담임, 아이 문서

아이 문서는 담당 반의 선생님과 관리자만 열 수 있습니다. 업데이트한 뒤 먼저 '설정, 반과 담임'에서 반을 만들고 담임을 선택합니다. 학생의 반은 아이 문서의 이름 아래에서 정합니다. 그전에는 관리자만 문서를 엽니다.

## 인터넷에 데모 공개 (pinah.win)

가상 자료만 담은 별도 데이터베이스를 Cloudflare Tunnel로 공개합니다. 실제 학생 정보나 얼굴이 등록된 앱은 이 주소에 연결하지 않습니다.

1. `jw_public` 데이터베이스를 새로 만듭니다.
2. `DEMO_PASSWORD`에 긴 무작위 값을 넣고 `PHOTO_SOURCE=demo FACE_ENGINE=demo`로 `demo.seed`를 한 번 실행합니다.
3. 서버는 `FACE_ENGINE=off SECURE_COOKIES=1`로 `127.0.0.1:8020`에서 실행합니다. 얼굴 사진을 받지 않습니다.
4. `cloudflared tunnel login`으로 pinah.win을 선택하고, 터널을 만들어 `http://127.0.0.1:8020`에 연결합니다.

`DATA_DIR`과 `FACE_KEY`도 다른 앱과 따로 사용합니다. 비밀번호와 터널 인증 파일은 저장소에 올리지 않습니다. 컴퓨터가 잠들거나 꺼지면 접속이 중단됩니다.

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

## 시험

```bash
cd backend
TEST_DATABASE_URL=postgresql://localhost/jw_test uv run pytest   # jw_test의 내용은 시험마다 삭제됨
uv run mypy
```

## 맥미니 설치

설치 전에 필요한 준비는 다섯 가지입니다.

1. FileVault를 켭니다.
2. 외장 SSD를 'APFS (암호화됨)'으로 포맷하고 백업 폴더를 만듭니다.
3. [Homebrew](https://brew.sh)를 설치합니다.
4. 교회 앱과 보호자 앨범의 주소 두 개를 교회 인터넷 주소로 연결하고, 공유기의 80번과 443번을 맥미니로 연결합니다.
5. 저장소를 홈 폴더 바로 아래에 내려받습니다.

그다음 `deploy/install.sh`를 실행합니다. 주소, 백업 폴더, 첫 관리자를 묻습니다. 다시 실행해도 기존 자료와 설정은 유지됩니다.

| 프로그램 | 접속 범위 |
| --- | --- |
| 교회 앱 | 교회 와이파이에서만. 외부 요청은 Caddy가 차단 |
| 보호자 앨범 | 외부 공개. 명단과 교사 기능 없음 |
| 사진 가져오기, 알림, 백업 | 외부 접속 없음 |

정전이나 재시동 후에는 맥미니에서 암호를 한 번 입력해야 서버가 시작됩니다. FileVault가 켜져 있기 때문입니다. 입력할 담당자를 미리 정합니다.

설치 후 휴대폰의 와이파이를 끄고 교회 앱 주소에 접속해서 차단 여부를 꼭 확인합니다.

## 업데이트

앱의 '설정, 업데이트와 백업'에서 '지금 설치'나 '새벽 3시 예약'을 누릅니다. 터미널에서는 `deploy/update.sh`를 실행합니다. 두 방법 모두 먼저 백업하고 새 버전을 설치합니다. 새 버전이 시작되지 않으면 이전 버전과 자료로 자동 복구합니다.

## 백업과 복원

매일 새벽 3시 이후 자동으로 백업하고 14일 동안 보관합니다. 이틀 넘게 백업이 없으면 관리자의 '홈' 화면에 표시됩니다.

같은 맥에서는 '설정, 업데이트와 백업'에서 백업을 골라 복원합니다. 직전 자료를 먼저 백업한 뒤 진행합니다.

다른 맥에서 복원하는 순서입니다.

1. 백업 SSD를 연결하고 `deploy/install.sh`의 관리자 등록 단계에서 멈춥니다 (Control+C).
2. 앱을 멈추고 빈 데이터베이스를 다시 만듭니다.
3. `backend`에서 `uv run --env-file ~/JuniorWorship/settings.env python -m app.backup restore <백업 폴더>`를 실행합니다.
4. `deploy/install.sh`를 다시 실행합니다.
5. 백업 이후 동의를 철회한 학생은 앱에서 다시 철회합니다.

얼굴 암호화 키는 백업에 들어가지 않습니다. 키(`FACE_KEY`)를 따로 보관하지 않으면 복원 후 얼굴만 다시 등록해야 합니다.

## 카카오 로그인 연결

1. [카카오 디벨로퍼스](https://developers.kakao.com)에서 앱을 만들고 카카오 로그인을 켭니다.
2. Redirect URI에 `https://교회 앱 주소/api/kakao/callback`을 등록합니다.
3. REST API 키와 클라이언트 시크릿을 `settings.env`에 입력하고 `deploy/install.sh`를 다시 실행합니다.
4. 교사는 아이디로 한 번 로그인한 뒤 설정에서 '카카오 연결'을 누릅니다.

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
| `FACE_KEY` | 얼굴 정보 암호화 키. 분실하면 얼굴을 다시 등록해야 함 |
| `PHOTO_SOURCE` | `google` |
| `GOOGLE_KEY_FILE` | 서비스 계정 JSON 파일 경로 |
| `GOOGLE_FOLDER_ID` | 사진 폴더 주소의 마지막 부분 |
| `GOOGLE_EVENT_FOLDER_ID` | 행사 문서 폴더 주소의 마지막 부분. 사진 폴더와 따로 만들어 공유 |
| `APP_URL` | 교회 앱 주소. 예: `https://app.example.kr` |
| `BACKUP_DIR` | 암호화한 외장 SSD 안의 백업 폴더 |
| `KAKAO_KEY`, `KAKAO_SECRET` | 카카오 로그인의 REST API 키와 클라이언트 시크릿 |
| `PUBLIC_URL` | 보호자 앨범의 외부 주소. 예: `https://album.example.kr` |
| `SOLAPI_KEY`, `SOLAPI_SECRET` | 솔라피 API 키. 카카오 채널과 템플릿은 `backend/church.toml`의 `[alerts]`에 입력 |
| `GEMINI_API_KEY` | Gemini API 열쇠. 화면에서 등록한 값이 우선 |
| `CHURCH_FILE` | 다른 교회의 설정 파일 경로. 기본값은 `backend/church.toml` |
| `FACE_ENGINE` | `opencv`. 얼굴 분류를 끄려면 `off` |

## 얼굴 모델

설치 프로그램이 모델 두 개를 `~/JuniorWorship/models/`에 내려받습니다. 개발용 실행에서는 `backend`에서 `uv run python -m app.install models models`를 실행합니다.

| 역할 | 출처 |
| --- | --- |
| 얼굴 검출 | [OpenCV YuNet](https://huggingface.co/opencv/face_detection_yunet) |
| 얼굴 식별 | [fal AuraFace-v1](https://huggingface.co/fal/AuraFace-v1)의 `glintr100.onnx` (261MB) |

그다음 `FACE_ENGINE=opencv`로 실행합니다. 가상 자료(`demo.seed`)와 함께 사용하면 가상 학생의 얼굴은 비어 있습니다. 학생 화면에서 본인 얼굴을 직접 등록해서 시험합니다.

카메라는 HTTPS 주소 또는 같은 컴퓨터의 `http://localhost:8000`에서만 동작합니다.

분류 기준값은 `backend/church.toml`의 `[faces]`에서 조정합니다. 실제 얼굴에서의 정확도는 확인하지 않음 상태입니다.
