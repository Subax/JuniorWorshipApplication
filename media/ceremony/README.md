# 시상식 영상과 음악 만들기

`frontend/public/ceremony/`의 파일을 다시 만드는 방법입니다. 앱을 실행하거나 설치할 때는 필요하지 않습니다. 그림, 음악, 캐릭터는 모두 이 폴더의 코드로 만든 것이며 외부 자료를 쓰지 않습니다.

준비: `g++`, `ffmpeg`, Python 3.13, `pip install --target ~/bpy bpy==5.3.1 scipy pillow`

```bash
export PYTHONPATH=~/bpy
nice -n 19 python3.13 movie.py ~/ceremony      # '영화' 네 편. 4코어에서 약 2시간
nice -n 19 python3.13 friends.py ~/ceremony    # '캐릭터' 세 편
python3.13 sound.py ../../frontend/public/ceremony
./encode.sh ~/ceremony
```

- 중단한 뒤 다시 실행하면 남은 장면부터 이어집니다. 장면을 고쳤으면 작업 폴더를 비웁니다.
- `--small`을 붙이면 작은 그림으로 구도를 빨리 확인합니다.

| 파일 | 하는 일 |
| --- | --- |
| `movie.py` | 카메라의 길, 장면의 순서, 합치기 |
| `gate.py` | 문, 기둥, 트로피의 모양과 재질(블렌더) |
| `sky.cpp` | 하늘, 해, 구름바다 |
| `warp.cpp` | 몇 장만 렌더링한 문을 거리 값으로 옮겨 사이 장면을 채움 |
| `finish.py` | 빛 번짐, 빛줄기, 금빛 잎, 색 보정 |
| `friends.py` | 새싹이와 양, 색종이 |
| `sound.py` | 음악과 효과음 |
