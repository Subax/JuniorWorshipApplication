"""해와 구름이 있는 아침 하늘. python sky.py 구도 너비 높이 나올파일.png"""
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, zoom

from clouds import cumulus
from views import VIEWS

# 구름: 씨앗, 높이, 기울기, 가운데 x, 바닥(수평선까지의 비율), 너비(그림 높이의 비율), 멀리 있는 정도
CLOUDS = {
    "wide": [(21, 0.16, 0.10, 0.30, 0.86, 0.52, 0.72), (5, 0.20, -0.1, 0.545, 0.82, 0.46, 0.66), (12, 0.17, 0.0, 0.06, 0.82, 0.50, 0.6),
             (3, 0.42, 0.10, 0.835, 0.86, 0.86, 0.16), (8, 0.30, -0.15, 0.575, 0.52, 0.30, 0.34), (15, 0.22, 0.1, 0.40, 0.27, 0.23, 0.3)],
    "tall": [(21, 0.16, 0.10, 0.26, 0.88, 0.34, 0.72), (5, 0.20, -0.1, 0.50, 0.84, 0.28, 0.62),
             (3, 0.42, 0.10, 0.745, 0.80, 0.46, 0.16), (15, 0.22, 0.1, 0.46, 0.26, 0.16, 0.3)],
}


def rgb(code: str) -> np.ndarray:
    return np.array([int(code[i : i + 2], 16) / 255 for i in (1, 3, 5)])


def mix(a, b, t):
    return a * (1 - t) + b * t


def ramp(t: np.ndarray, *stops: tuple[float, str]) -> np.ndarray:
    at, colors = [s[0] for s in stops], np.array([rgb(s[1]) for s in stops])
    return np.stack([np.interp(t, at, colors[:, k]) for k in range(3)], -1)


def wisps(h: int, w: int, seed: int, stretch: float, size: float) -> np.ndarray:
    """바람에 쓸린 높은 구름."""
    r, out = np.random.default_rng(seed), np.zeros((h, w))
    for k in range(6):
        cell = size * h / 2**k
        grid = r.normal(size=(int(h / cell) + 4, int(w / cell / stretch) + 4))
        out += zoom(grid, (h / (grid.shape[0] - 3), w / (grid.shape[1] - 3)), order=3)[:h, :w] * 0.55**k
    return out


@lru_cache
def cloud(seed: int, cells: int, tall: float, lean: float):
    kept = Path(f"/tmp/cloud-{seed}-{cells}-{tall}-{lean}.npz")
    if kept.exists():
        return tuple(np.load(kept)[k] for k in ("lit", "sky", "cover"))
    lit, sky, cover = cumulus(seed, cells, tall, lean)
    np.savez(kept, lit=lit, sky=sky, cover=cover)
    return lit, sky, cover


def paint(view: str, w: int, h: int) -> np.ndarray:
    look = VIEWS[view]
    x, y = np.meshgrid((np.arange(w) + 0.5) / h, (np.arange(h) + 0.5) / h)
    wide, hor = w / h, look["horizon"]
    sx, sy = look["sun"][0] * wide, look["sun"][1]
    up = np.clip(1 - y / hor, 0, 1)
    img = ramp(up, (0, "#FFEFD8"), (0.16, "#F6EDE4"), (0.36, "#CFE4F6"), (0.68, "#97C8F2"), (1, "#69ADEA"))
    d = np.hypot((x - sx) / 1.15, y - sy) / (0.50 * min(wide, 1.0))  # 해무리의 크기는 그림의 너비를 따른다.
    img = mix(img, rgb("#FFDFB0"), (0.86 * np.exp(-((d / 0.88) ** 1.6)))[..., None])
    img = mix(img, rgb("#FFF0CC"), (0.90 * np.exp(-((d / 0.30) ** 1.5)))[..., None])
    # 높은 구름은 해에 가까울수록 금빛이다.
    swept = wisps(h, w, 4, 5.5, 0.16)
    slope = np.clip((swept - 0.35) / 1.9, 0, 1) ** 1.2 * np.clip(up * 1.6 - 0.35, 0, 1)
    img = mix(img, mix(rgb("#FFFFFF"), rgb("#FFF1CF"), np.exp(-((d / 1.0) ** 2))[..., None]), (0.62 * slope)[..., None])
    cells = 220 if h < 900 else 800
    for seed, tall, lean, cx, base, size, away in CLOUDS.get(view, CLOUDS["wide"]):
        lit, sky, cover = cloud(seed, int(cells * (1 if size > 0.6 or view == "tall" else 0.6)), tall, lean)
        k = size * h / lit.shape[1]
        lit, sky, cover = (zoom(v, k, order=1) for v in (lit, sky, cover))
        n, m = lit.shape
        left, top = int(cx * w - m / 2), int(base * hor * h - n * 0.90)
        y0, y1, x0, x1 = max(top, 0), min(top + n, h), max(left, 0), min(left + m, w)
        lit, sky, cover = (v[y0 - top : y1 - top, x0 - left : x1 - left, None] for v in (lit, sky, cover))
        near = np.exp(-((d[y0:y1, x0:x1] / 1.1) ** 2))[..., None]
        shade = mix(rgb("#9DB4E2"), rgb("#C9D8F3"), np.clip(sky, 0, 1))
        shade = mix(shade, rgb("#F3D3C4"), 0.55 * near + 0.18 * (1 - np.clip(sky, 0, 1)))
        bright = mix(rgb("#FFFBF2"), rgb("#FFF0C8"), near)
        color = mix(shade, bright, np.clip(lit / 0.60, 0, 1) ** 0.9)
        back = img[y0:y1, x0:x1]
        color = mix(color, back, away * 0.75)
        fade = np.clip((hor - y[y0:y1, x0:x1, None]) / 0.05, 0, 1)
        img[y0:y1, x0:x1] = mix(back, color, cover * fade * (1 - away * 0.25))
    # 해
    img = 1 - (1 - img) * (1 - (0.9 * np.exp(-((d / 0.13) ** 2)))[..., None] * rgb("#FFF7E0"))
    img = 1 - (1 - img) * (1 - (0.16 * np.exp(-((d / 0.5) ** 1.4)))[..., None] * rgb("#FFD9A0"))
    return img.clip(0, 1)


if __name__ == "__main__":
    view, w, h, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    Image.fromarray((paint(view, w, h) * 255 + 0.5).astype(np.uint8)).save(out)
