"""렌더링한 골짜기에 하늘과 햇살을 더하고 색을 다듬어 기본 배경을 만든다. python paint_valley.py 구도 땅.npy 나올파일.webp"""
import base64
import io
import os
import sys

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, gaussian_filter1d, maximum_filter, uniform_filter

from sky import mix, paint, rgb
from views import VIEWS

LIGHT = np.array([0.2026, 0.7152, 0.0722])
FLOOR, SOFT = 0.715, 0.045
VIVID, RICHEST = 1.48, 0.185
SKYLINE = 0.66  # 산등성이의 초록이 시작되는 높이(수평선까지의 비율)
READABLE = 0.365  # 어떤 글자색이든 대비가 4.5:1을 넘는 밝기


def linear(v):
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def coded(v):
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.maximum(v, 1e-9) ** (1 / 2.4) - 0.055)


M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2019034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]])
M2 = np.array([[0.2004542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099], [0.0259040371, 0.7827717662, -0.8086757660]])


def lab(v):
    return np.cbrt(v @ M1.T) @ M2.T


def unlab(v):
    return (v @ np.linalg.inv(M2).T) ** 3 @ np.linalg.inv(M1).T


def edges(v: np.ndarray, reach: int, keep: float) -> np.ndarray:
    """윤곽은 남기고 고르게 한 밝기(guided filter). 윤곽 둘레에 후광이 생기지 않는다."""
    mean = lambda a: uniform_filter(a, 2 * reach + 1, mode="nearest")
    middle, spread = mean(v), mean(v * v)
    a = (spread - middle**2) / (spread - middle**2 + keep)
    return mean(a) * v + mean(middle * (1 - a))


def finish(view: str, raw: np.ndarray) -> np.ndarray:
    h, w = raw.shape[:2]
    look = VIEWS[view]
    # 렌즈 때문에 함께 흐려진 하늘을 또렷한 그림으로 되돌린다.
    sky = linear(paint(view, w, h))
    blur = look["lens"] / look["focus"] / (2 * look["half"]) * w / 4
    soft = np.stack([gaussian_filter(sky[..., k], blur, mode="nearest") for k in range(3)], -1)
    img = raw[..., :3] + (1 - gaussian_filter(raw[..., 3:4], (1, 1, 0))) * (sky - soft)
    x, y = np.meshgrid((np.arange(w) + 0.5) / h, (np.arange(h) + 0.5) / h)
    sx, sy = look["sun"][0] * w / h, look["sun"][1]
    d = np.hypot((x - sx) / 1.2, y - sy) / min(w / h, 1.0)
    # 해에서 내려오는 빛줄기
    r = np.random.default_rng(5)
    angle = np.arctan2(y - sy, x - sx)
    comb = gaussian_filter1d(r.normal(size=900), 7, mode="wrap") * 3 + gaussian_filter1d(r.normal(size=900), 20, mode="wrap") * 4
    comb = np.clip((comb - comb.min()) / np.ptp(comb) - 0.45, 0, 1)
    shaft = np.interp((angle + np.pi) / (2 * np.pi) * 900, np.arange(900), comb) * np.clip(np.sin(np.clip(angle, 0, np.pi)), 0, 1) * np.exp(-((d / 0.5) ** 1.6)) * np.clip(d / 0.12, 0, 1)
    warm = linear(rgb("#FFDDA0"))
    img = img + (0.50 * shaft + 0.09 * np.exp(-((d / 0.36) ** 1.4)))[..., None] * warm * np.clip(1.15 - img, 0, 1)
    # 밝은 곳의 은은한 번짐
    hot = np.clip(img - 0.8, 0, 1.5)
    for size, power in ((0.006, 0.14), (0.025, 0.09)):
        img = img + power * np.stack([gaussian_filter(hot[..., k], size * h) for k in range(3)], -1)
    # 밝기: 그늘진 넓은 곳은 노출을 올리듯 밝혀 글자가 보이게 하고, 풀과 나무의 섬세한 명암은 남긴다.
    img = lab(np.maximum(img, 0))
    base = edges(img[..., 0], round(h * 0.016), 0.0012)
    lifted = FLOOR + SOFT * np.logaddexp(0, (base - FLOOR) / SOFT)
    img = img * (lifted / np.maximum(base, 0.05))[..., None]
    light, tint = img[..., 0], img[..., 1:]
    light = light + 0.052 * np.sin((np.clip(light, 0.70, 1.0) - 0.85) / 0.15 * np.pi)  # 밝은 곳과 그늘을 조금 더 나눈다.
    light = np.where(light > 0.90, 0.90 + 0.105 * np.tanh((light - 0.90) / 0.105), light)
    vivid = np.hypot(tint[..., 0], tint[..., 1])[..., None]
    # 흰 꽃잎이 아침 햇빛에 누렇게 보이지 않게 한다. 하늘의 금빛은 그대로 둔다.
    pale = np.clip((light[..., None] - 0.86) / 0.08, 0, 1) * np.clip((0.10 - vivid) / 0.05, 0, 1) * raw[..., 3:4]
    tint = tint * (1 - 0.55 * pale)
    # 옅은 색을 더 맑게 하되 형광색이 되지 않게 한다.
    more = mix(1.15, VIVID, raw[..., 3:4])  # 하늘은 이미 고른 색이라 조금만 바꾼다.
    tint = tint * more * np.tanh(vivid * more / RICHEST) * RICHEST / np.maximum(vivid * more, 1e-6)
    img = unlab(np.concatenate([light[..., None], tint], -1)).clip(0, 1)
    # 글자 한 자 크기의 칸마다 밝기를 재어, 모자란 곳만 부드럽게 더 밝힌다.
    for _ in range(4):
        cells = Image.fromarray((coded(img) * 255).astype(np.uint8)).resize((60, 60), Image.Resampling.BOX)
        need = np.maximum(1, READABLE / (linear(np.asarray(cells) / 255) @ LIGHT))
        if need.max() <= 1:
            break
        need = maximum_filter(need, 2)
        gain = np.asarray(Image.fromarray(need.astype(np.float32)).resize((w, h), Image.Resampling.BICUBIC))
        img = (img * np.maximum(gain, 1)[..., None] ** 1.05).clip(0, 1)
    return coded(img)


def field(art: np.ndarray, dry: np.ndarray, high: int) -> Image.Image:
    """대표 색으로 물들일 풀과 나무. 초록일수록 진한, 투명도만 있는 그림. dry는 호수가 아닌 자리다."""
    tint = lab(linear(art))[..., 1:]
    hue, much = np.degrees(np.arctan2(tint[..., 1], tint[..., 0])) % 360, np.hypot(tint[..., 0], tint[..., 1])
    green = np.clip((hue - 88) / 14, 0, 1) * np.clip((192 - hue) / 16, 0, 1) * np.clip((much - 0.018) / 0.03, 0, 1)
    h, w = green.shape
    y = np.linspace(0, 1, h)[:, None]
    green = green * dry * np.clip((y - SKYLINE * VIEWS[view]["horizon"]) / 0.03, 0, 1)
    small = Image.fromarray((green * 255).astype(np.uint8)).resize((round(high * w / h), high), Image.Resampling.LANCZOS)
    blank = Image.new("L", small.size, 0)
    return Image.merge("RGBA", (blank, blank, blank, small))


if __name__ == "__main__":
    view, source, out = sys.argv[1:4]
    raw = np.load(source).astype(np.float64)
    h, w = raw.shape[:2]
    art = finish(view, raw)
    field(art, raw[..., 4], 900 if h > w else 700).save(out.replace(".webp", "-field.webp"), "WEBP", quality=1, alpha_quality=45, method=6)
    # 고운 입자는 넓은 하늘에 색의 띠가 생기는 것을 막는다.
    art = Image.fromarray((art * 255 + np.random.default_rng(1).uniform(0, 1, (h, w, 1))).clip(0, 255).astype(np.uint8))
    art.save(out, quality=int(sys.argv[4]) if len(sys.argv) > 4 else 80, method=6)
    small, tiny = (26 if h > w else 40), io.BytesIO()
    art.resize((small, round(small * h / w)), Image.Resampling.BOX).save(tiny, "WEBP", quality=60, method=6)
    dark = linear(np.asarray(art.resize((60, 60), Image.Resampling.BOX)) / 255) @ LIGHT
    print(out, art.size, [os.path.getsize(f) // 1024 for f in (out, out.replace(".webp", "-field.webp"))], "KB, 가장 어두운 곳의 밝기", round(float(dark.min()), 3))
    print("style.css에 넣을 작은 미리보기: data:image/webp;base64," + base64.b64encode(tiny.getvalue()).decode())
