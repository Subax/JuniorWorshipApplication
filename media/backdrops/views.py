"""구도. 하늘(sky.py), 땅(valley.py), 마무리(paint_valley.py)가 같은 값을 쓴다."""

VIEWS = {
    # horizon, sun: 그림의 비율. half: 화각(가로 절반의 tan). eye: 눈높이(m). spur: 예배당 언덕의 자리(m)
    # focus, lens: 초점 거리와 렌즈 구멍의 지름(m)
    "wide": dict(horizon=0.52, sun=(0.225, 0.185), half=0.50, eye=0.64, spur=(68, 165), focus=1.8, lens=0.0065),
    "tall": dict(horizon=0.365, sun=(0.260, 0.120), half=0.36, eye=0.80, spur=(27, 165), focus=1.8, lens=0.0065),
}
