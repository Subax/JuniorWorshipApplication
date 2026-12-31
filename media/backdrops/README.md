# 배경 그림 만들기

`frontend/public/backgrounds`의 그림을 만드는 코드입니다. 그림을 고칠 때만 사용합니다. 앱은 이 폴더를 읽지 않습니다. 모든 그림은 코드로만 만들었고, 다른 사람의 사진이나 모델은 사용하지 않았습니다.

1. `pip install --target <폴더> bpy`로 Blender를, 별도의 가상 환경에 `numpy pillow scipy`를 설치합니다.
2. 아래 명령을 이 폴더에서 실행합니다. `sky.py`와 `paint_*.py`는 가상 환경의 python으로 실행합니다.

## 기본 배경: 들꽃 언덕의 아침

```bash
# 가로
python sky.py wide 2560 1600 /tmp/sky.png
PYTHONPATH=<폴더> python valley.py wide 2560 1600 36 /tmp/sky.png /tmp/wide.npy
python paint_valley.py wide /tmp/wide.npy ../../frontend/public/backgrounds/dawn.webp 89
# 세로
python sky.py tall 1440 2160 /tmp/sky.png
PYTHONPATH=<폴더> python valley.py tall 1440 2160 36 /tmp/sky.png /tmp/tall.npy
python paint_valley.py tall /tmp/tall.npy ../../frontend/public/backgrounds/dawn-tall.webp 83
```

| 파일 | 하는 일 |
| --- | --- |
| `views.py` | 가로와 세로의 구도. 수평선, 해, 눈높이, 예배당의 자리 |
| `clouds.py`, `sky.py` | 구름의 두께에 햇빛을 통과시켜 하늘을 그림 |
| `valley.py` | 들판, 호수, 숲, 산, 예배당, 꽃, 홀씨를 Blender로 렌더링 |
| `paint_valley.py` | 햇살과 색을 다듬고 `webp`로 저장 |

- **시험 렌더링:** 너비와 높이를 960과 600, 표본 수를 20으로 줄이면 4코어에서 약 2분이 걸립니다. 완성 크기는 한 장에 약 15분입니다.
- **꽃의 자리:** `valley.py`의 `FRAME`에 그림 속 비율로 적습니다. 카드와 글자가 놓이는 가운데는 비워 둡니다.
- **대표 색:** 그림과 함께 `-field.webp`가 저장됩니다. 풀과 나무의 자리만 담은 그림입니다. 교회의 대표 색이 초록이 아니면 `style.css`가 이 자리만 그 색으로 물들입니다.
- **글자 대비:** `paint_valley.py`가 어두운 칸을 찾아 `READABLE`까지 밝힙니다. 그림을 바꾸면 `backend/tests/test_backdrops.py`를 실행합니다.
- **미리보기:** `paint_valley.py`가 출력하는 `data:` 주소를 `style.css`의 `--scene-wide`, `--scene-tall`에 넣습니다.

## 계절 배경

`spring`, `fall`, `snow`, `xmas`, `camp`는 `season.py`로, 바다는 `sea.py`로 만듭니다.

```bash
PYTHONPATH=<폴더> python season.py spring 1500 1050 20 /tmp/spring.png && python paint_season.py spring /tmp/spring.png spring.webp
PYTHONPATH=<폴더> python sea.py 1500 1050 24 /tmp/sea.png && python paint_season.py sea /tmp/sea.png sea.webp
```
