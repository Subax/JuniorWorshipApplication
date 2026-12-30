"""빛 번짐, 빛줄기, 금빛 먼지와 잎, 색 보정. 렌더링한 실수 그림을 화면에 보일 그림으로 바꾼다."""

import math

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage


def small(image: np.ndarray, by: int) -> np.ndarray:
    h, w = image.shape[0] // by * by, image.shape[1] // by * by
    return image[:h, :w].reshape(h // by, by, w // by, by, -1).mean((1, 3))


def large(image: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    ys = (np.arange(shape[0]) + 0.5) * image.shape[0] / shape[0] - 0.5
    xs = (np.arange(shape[1]) + 0.5) * image.shape[1] / shape[1] - 0.5
    y0, x0 = np.clip(np.floor(ys).astype(int), 0, image.shape[0] - 2), np.clip(np.floor(xs).astype(int), 0, image.shape[1] - 2)
    fy, fx = np.clip(ys - y0, 0, 1)[:, None, None].astype("f4"), np.clip(xs - x0, 0, 1)[None, :, None].astype("f4")
    rows = image[y0] * (1 - fy) + image[y0 + 1] * fy
    return rows[:, x0] * (1 - fx) + rows[:, x0 + 1] * fx


def rays(bright: np.ndarray, center: tuple[float, float], reach: float = 0.75) -> np.ndarray:
    """밝은 곳에서 바깥으로 뻗는 빛줄기. center는 0~1 좌표."""
    h, w = bright.shape[:2]
    middle = np.array([center[1] * h, center[0] * w])
    out = bright
    for step in range(5):
        total, count = 0, 4
        for k in range(count):
            shrink = 1 - reach * k / count / 4 ** (4 - step) * 0.98
            total = total + np.dstack([ndimage.affine_transform(out[..., c], [shrink, shrink], middle * (1 - shrink), order=1, mode="constant") for c in range(3)])
        out = total / count
    return out


def glow(image: np.ndarray, *, center=(0.5, 0.4), shafts: float = 0.0, bloom: float = 0.16, start: float = 1.1, reach: float = 0.75, near: float = 0.0) -> np.ndarray:
    size = image.shape[:2]
    quarter = np.minimum(small(image, 4), 14).astype("f4")
    level = quarter.max(2, keepdims=True)
    bright = quarter * np.clip((level - start) / np.maximum(level, 1e-4), 0, 1)
    k = size[1] / 1600
    soft = sum(large(ndimage.gaussian_filter(small(bright, by), (s * k, s * k, 0)), bright.shape[:2]) * w for by, s, w in ((1, 3, 0.5), (3, 6, 0.8), (6, 13, 0.9)))
    extra = soft * bloom
    if shafts:
        source = small(bright, 2)
        if near:  # 가운데의 빛만 퍼뜨린다. 멀리 있는 해가 줄무늬로 번지지 않게 한다.
            h, w = source.shape[:2]
            ys, xs = np.mgrid[0:h, 0:w]
            source = source * np.exp(-((np.hypot(xs / w - center[0], (ys / h - center[1]) * h / w) / near) ** 4))[..., None].astype("f4")
        extra = extra + large(rays(source, center, reach), bright.shape[:2]) * shafts
    return image + large(extra * np.array([1.06, 0.80, 0.52], "f4"), size)  # 번지는 빛은 금빛으로


def leaf_shape(length: float, a: float, b: float, c: float) -> tuple[list, list, float]:
    """세 축으로 돌아간 잎을 두 반쪽으로 나눠 화면에 비춘다."""
    turn = lambda p: _turn(p, a, b, c)  # noqa: E731
    halves = []
    for side in (-1, 1):
        rim = [(t - 0.5, side * 0.24 * math.sin(math.pi * t**0.8), 0.10 * abs(math.sin(math.pi * t))) for t in np.linspace(0, 1, 14)]
        halves.append([(p[0] * length, p[1] * length) for p in map(turn, [*rim, (0.5, 0, 0), (-0.5, 0, 0)])])
    facing = abs(math.cos(a) * math.cos(b))
    return halves[0], halves[1], facing


def _turn(p, a, b, c):
    x, y, z = p
    y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    x, z = x * math.cos(b) + z * math.sin(b), -x * math.sin(b) + z * math.cos(b)
    return x * math.cos(c) - y * math.sin(c), x * math.sin(c) + y * math.cos(c)


def drift(shape: tuple[int, int], phase: float, *, dust: int = 170, leaves: int = 26, seed: int = 4, burst: float | None = None, power: float = 1.0) -> np.ndarray:
    """phase 0~1이 한 바퀴인 금빛 먼지와 잎. 끝과 처음이 정확히 이어진다. burst가 있으면 아래에서 한 번 솟구친다."""
    h, w = shape
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w, 3), "f4")
    k = w / 1600
    gold = np.array([1.0, 0.66, 0.26], "f4")
    for _ in range(dust):
        x, y, near, tempo, wave, fast = rng.random(), rng.random(), rng.random() ** 2.2, rng.random(), rng.random() * math.tau, rng.integers(1, 3)
        yy = (y - phase * fast) % 1.0 * 1.2 - 0.1
        xx = (x + 0.018 * math.sin(math.tau * (phase * rng.integers(1, 3) + tempo)) + 0.01 * math.cos(math.tau * phase + wave)) * 1.06 - 0.03
        twinkle = 0.45 + 0.55 * math.sin(math.tau * (phase * rng.integers(2, 6) + tempo)) ** 2
        fade = min(1, yy / 0.12 + 0.6, (1.05 - yy) / 0.15) if 0 < 1.05 - yy else 0
        spot(out, xx * w, yy * h, (1.1 + near * 8) * k, gold * max(fade, 0) * twinkle * (0.9 if near < 0.25 else 0.11) * power, near > 0.25)
    if leaves:
        layer = {}
        for n in range(leaves):
            x, y, near = rng.random(), rng.random(), rng.random() ** 1.6
            spins, start, sway = rng.integers(1, 4, 3) * rng.choice([-1, 1], 3), rng.random(3) * math.tau, rng.random()
            if burst is None:
                yy = (y + phase * (1 if near < 0.6 else 2)) % 1.0 * 1.3 - 0.15
                xx = x * 1.1 - 0.05 + 0.05 * math.sin(math.tau * (phase + sway))
            else:
                go, lean = 0.55 + y * 0.75, (x - 0.5) * 1.5
                t = max(0.0, burst - sway * 0.22)
                yy, xx = 1.12 - go * 2.1 * t + 0.62 * t * t + (0 if t else 9), 0.5 + lean * (0.25 + t * 0.9) * (1 - 0.25 * t)
            a, b, c = start + math.tau * spins * (phase if burst is None else burst * 1.1)
            length = (18 + 44 * near) * k
            one, two, facing = leaf_shape(length * 3, a, b, c)
            blur = 0 if near < 0.45 else 1 if near < 0.75 else 2
            layer.setdefault(blur, Image.new("RGBA", (w, h)))
            tone = 0.62 + 1.1 * facing**3
            patch_size = int(length * 1.7) + 4
            patch = Image.new("RGBA", (patch_size * 3, patch_size * 3))
            pen = ImageDraw.Draw(patch)
            for half, shade in ((one, 1.0), (two, 0.62)):
                color = tuple(int(255 * min(1, v * tone * shade * 0.62)) for v in (1.0, 0.69, 0.27))
                pen.polygon([(px + patch_size * 1.5, py + patch_size * 1.5) for px, py in half], fill=(*color, 255))
            patch = patch.resize((patch_size, patch_size), Image.Resampling.LANCZOS)
            _paste(layer[blur], patch, int(xx * w - patch_size / 2), int(yy * h - patch_size / 2))
        cover = np.zeros((h, w, 1), "f4")
        for blur, picture in layer.items():
            plane = np.asarray(picture, "f4") / 255
            rgb, alpha = (plane[..., :3] / 0.62) ** 2.2 * plane[..., 3:], plane[..., 3:]
            if blur:
                sigma = (1.6 if blur == 1 else 4.0) * k
                rgb, alpha = ndimage.gaussian_filter(rgb, (sigma, sigma, 0)), ndimage.gaussian_filter(alpha, (sigma, sigma, 0))
            out = out * (1 - alpha) + rgb * 1.7 * power
            cover = cover + alpha * (1 - cover)
        return np.dstack([out, cover])
    return np.dstack([out, np.zeros((h, w, 1), "f4")])


def _paste(picture: Image.Image, patch: Image.Image, x: int, y: int) -> None:
    left, top = max(0, -x), max(0, -y)
    right, low = min(patch.width, picture.width - x), min(patch.height, picture.height - y)
    if left < right and top < low:
        picture.alpha_composite(patch.crop((left, top, right, low)), (x + left, y + top))


def spot(out: np.ndarray, x: float, y: float, radius: float, color: np.ndarray, disc: bool) -> None:
    reach = int(radius * (1.3 if disc else 3)) + 2
    x0, x1, y0, y1 = max(0, int(x) - reach), min(out.shape[1], int(x) + reach), max(0, int(y) - reach), min(out.shape[0], int(y) + reach)
    if x0 >= x1 or y0 >= y1:
        return
    ys, xs = np.mgrid[y0:y1, x0:x1]
    far = np.hypot(xs - x, ys - y) / radius
    shape = np.clip((1 - far) * radius / 2, 0, 1) * (0.7 + 0.3 * far) if disc else np.exp(-far * far * 1.6) * 1.6
    out[y0:y1, x0:x1] += (shape[..., None] * color).astype("f4")


def golden(image: np.ndarray) -> np.ndarray:
    """레몬색으로 치우친 밝은 빛을 금빛으로 옮긴다. 주황과 흰빛, 푸른빛은 그대로 둔다."""
    red, green, blue = (image[..., k] for k in range(3))
    wide = np.maximum(red - blue, 1e-4)
    over = np.maximum((green - blue) / wide - 0.66, 0)  # 0.5는 주황, 1은 레몬색
    share = np.clip((red - blue - 0.04) / 0.08, 0, 1)
    out = image.copy()
    out[..., 1] = green - np.minimum(over, 0.6) * 0.58 * wide * share
    return out


def grade(image: np.ndarray, exposure: float, *, vignette: float = 0.42, wash: float = 0.0) -> np.ndarray:
    h, w = image.shape[:2]
    ys, xs = np.mgrid[-1 : 1 : h * 1j, -1 : 1 : w * 1j]
    image = image * exposure * (1 - vignette * np.clip((xs * xs * 0.62 + ys * ys * 0.55), 0, 1.4) ** 1.3)[..., None]
    grey = image @ np.array([0.2126, 0.7152, 0.0722])
    image = np.maximum(grey[..., None] + (image - grey[..., None]) * 1.12, 0)
    # 영화 필름처럼 밝은 곳이 색을 잃고 흰빛으로 넘어가는 곡선(ACES, Stephen Hill의 근사식)
    image = image @ np.array([[0.59719, 0.07600, 0.02840], [0.35458, 0.90834, 0.13383], [0.04823, 0.01566, 0.83777]]) * 1.75
    image = (image * (image + 0.0245786) - 0.000090537) / (image * (0.983729 * image + 0.4329510) + 0.238081)
    image = image @ np.array([[1.60475, -0.10208, -0.00327], [-0.53108, 1.10813, -0.07276], [-0.07367, -0.00605, 1.07602]])
    image = np.clip(image, 0, 1) ** (1 / 2.2)
    image = image * image * (3 - 2 * image) * 0.30 + image * 0.70
    image = golden(image)
    if wash:
        image = image + (np.array([1.0, 0.965, 0.87]) - image) * wash
    noise = np.random.default_rng(1).normal(0, 0.0035, (h, w, 1))  # 넓은 하늘에 줄이 생기지 않게 한다.
    return (np.clip(image + noise, 0, 1) * 255 + 0.5).astype("u1")
