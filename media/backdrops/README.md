# 배경 그림 만들기

`frontend/public/backgrounds`의 그림 여덟 장을 만드는 코드입니다. 그림을 고칠 때만 사용합니다. 앱은 이 폴더를 읽지 않습니다.

1. `pip install --target <폴더> bpy`로 Blender를, 별도의 가상 환경에 `numpy pillow scipy`를 설치합니다.
2. 땅을 렌더링합니다. 4코어를 다른 작업과 나눠 쓸 때 한 장에 2~10분이 걸렸습니다.
3. 하늘과 빛을 그려 `webp`로 저장합니다.

```bash
# 기본 배경: 가로와 세로
PYTHONPATH=<폴더> python hills.py 2080 1300 24 /tmp/wide.png wide 2 && python paint_hills.py /tmp/wide.png dawn.webp
PYTHONPATH=<폴더> python hills.py 1240 1860 24 /tmp/tall.png tall 2 && python paint_hills.py /tmp/tall.png dawn-tall.webp
# 계절 배경: spring fall snow xmas camp, 바다는 sea.py
PYTHONPATH=<폴더> python season.py spring 1500 1050 20 /tmp/spring.png && python paint_season.py spring /tmp/spring.png spring.webp
PYTHONPATH=<폴더> python sea.py 1500 1050 24 /tmp/sea.png && python paint_season.py sea /tmp/sea.png sea.webp
```

- **기본 배경의 색:** 그림에는 대표 색에 더할 빛만 담깁니다. 언덕의 색은 `style.css`가 교회의 대표 색으로 칠합니다.
- **미리보기:** `paint_hills.py`가 출력하는 `data:` 주소를 `style.css`의 `--scene-wide`, `--scene-tall`에 넣습니다.
- **글자 대비:** 그림을 바꾸면 `backend/tests/test_backdrops.py`를 실행합니다.
