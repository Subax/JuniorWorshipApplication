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

`http://127.0.0.1:8000`에서 아이디 `demo`, 비밀번호 `demo-password`로 로그인합니다. 학생용 태블릿 화면은 아이디 `tablet`, 같은 비밀번호입니다.

보호자 앨범은 다른 터미널에서 같은 환경 변수로 `uv run uvicorn --factory app.main:build_public --port 8001`을 실행해서 확인합니다.

## 시험

```bash
cd backend
TEST_DATABASE_URL=postgresql://localhost/jw_test uv run pytest   # jw_test의 내용은 시험마다 삭제됨
uv run mypy
```

## 실제 드라이브 연결

1. 구글 클라우드에서 Drive API를 켜고 서비스 계정과 JSON 키를 만듭니다.
2. 교회 드라이브에 사진 폴더를 만들고 서비스 계정 이메일을 편집자로 추가합니다.
3. 같은 폴더를 교사들에게 편집자로 공유합니다. '링크가 있는 모든 사용자' 공유는 사용하지 않습니다.
4. 아래 환경 변수를 설정합니다. 키 파일은 저장소에 올리지 않습니다.
5. `uv run python -m app.create_admin`으로 첫 관리자를 등록합니다.
6. 세 프로그램을 함께 실행합니다.

| 프로그램 | 명령 | 접속 범위 |
| --- | --- | --- |
| 교회 앱 | `uvicorn --factory app.main:build --port 8000` | 교회 와이파이에서만 |
| 보호자 앨범 | `uvicorn --factory app.main:build_public --port 8001` | 외부 공개. 명단과 교사 기능 없음 |
| 사진 가져오기와 알림 | `python -m app.worker` | 외부 접속 없음 |

공유기에서는 8001번 쪽 주소만 외부에 엽니다.

| 환경 변수 | 값 |
| --- | --- |
| `DATABASE_URL` | PostgreSQL 주소 |
| `FACE_KEY` | 얼굴 정보 암호화 키. 분실하면 얼굴을 다시 등록해야 함 |
| `PHOTO_SOURCE` | `google` |
| `GOOGLE_KEY_FILE` | 서비스 계정 JSON 파일 경로 |
| `GOOGLE_FOLDER_ID` | 사진 폴더 주소의 마지막 부분 |
| `GOOGLE_EVENT_FOLDER_ID` | 행사 문서 폴더 주소의 마지막 부분. 사진 폴더와 따로 만들어 공유 |
| `PUBLIC_URL` | 보호자 앨범의 외부 주소. 예: `https://album.example.kr` |
| `SOLAPI_KEY`, `SOLAPI_SECRET` | 솔라피 API 키. 카카오 채널과 템플릿은 `backend/church.toml`의 `[alerts]`에 입력 |
| `CHURCH_FILE` | 다른 교회의 설정 파일 경로. 기본값은 `backend/church.toml` |
| `FACE_ENGINE` | `opencv`. 얼굴 분류를 끄려면 `off` |

## 얼굴 모델

`backend/models/`에 두 파일이 필요합니다. 출처는 [OpenCV Zoo](https://github.com/opencv/opencv_zoo)입니다.

- `face_detection_yunet_2023mar.onnx`
- `face_recognition_sface_2021dec.onnx`

분류 기준값은 `backend/church.toml`의 `[faces]`에서 조정합니다. 실제 얼굴에서의 정확도는 확인하지 않음 상태입니다.
