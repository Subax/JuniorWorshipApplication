"""바람을 타고 흩어지는 민들레 홀씨. 네 배로 그려 줄인다."""
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter
S = 4
# 자리(가로와 세로의 비율), 크기(높이의 비율), 기울기(도), 흐림(높이의 비율), 진하기
WIDE = [(.872, .205, .080, 24, 0, .9), (.945, .095, .046, 38, .0006, .75), (.79, .345, .038, 12, .0006, .7), (.915, .43, .030, 30, .0008, .7), (.70, .085, .026, 33, .0009, .5),
        (.955, .62, .120, 20, .0032, .6), (.60, .25, .018, 20, .001, .45), (.36, .47, .020, 30, .001, .6)]
TALL = [(.735, .115, .056, 24, 0, .75), (.60, .055, .028, 36, .0006, .65), (.86, .215, .028, 14, .0006, .65), (.20, .50, .020, 30, .0008, .6), (.80, .66, .074, 20, .0026, .6), (.70, .30, .018, 20, .0008, .5)]
def seed(px, tilt, rng):
    n = int(px * 2.6) * S; im = Image.new("L", (n, n)); d = ImageDraw.Draw(im); c = n / 2; R = px * S
    up = np.array([np.sin(np.radians(tilt)), -np.cos(np.radians(tilt))]); side = np.array([-up[1], up[0]])
    P = lambda a, b: tuple(c + R * (a * side + b * up))
    w = max(1, round(S * px / 95))
    hub = (0, .05); tail = (.05, -.78)
    d.line([P(*hub), P(.03, -.35), P(*tail)], fill=255, width=w + 1, joint="curve")
    q = [P(.05 + k * .022 * np.sin(np.pi * t) ** .8, -.78 - .20 * t) for k, t in [(1, t) for t in np.linspace(0, 1, 12)] + [(-1, t) for t in np.linspace(1, 0, 12)]]
    d.polygon(q, fill=255)
    for k in range(34):
        a = np.radians(np.linspace(-82, 82, 34)[k] + rng.normal(0, 2)); ln = rng.uniform(.74, .92) * (1 - .10 * abs(np.sin(a))); depth = rng.uniform(.75, 1)
        pts = [P(np.sin(a) * ln * t * depth, .05 + np.cos(a) * ln * t * .82 + .06 * t * t) for t in np.linspace(0, 1, 7)]
        d.line(pts, fill=int(120 + 90 * depth), width=w)
        for _ in range(26):                                    # 살마다 돋은 솜털. 끝으로 갈수록 촘촘하다
            t = rng.uniform(.45, 1) ** .7; k0 = min(int(t * 6), 5); f = t * 6 - k0; x, y = [p * (1 - f) + q * f for p, q in zip(pts[k0], pts[k0 + 1])]
            z = a + np.radians(rng.normal(0, 38)); l = R * rng.uniform(.03, .075); v = np.sin(z) * side + np.cos(z) * up; d.line([(x, y), (x + l * v[0], y + l * v[1])], fill=62, width=max(1, w // 2))
    return np.asarray(im.resize((n // S, n // S), Image.LANCZOS)).astype(float) / 255
def plant(img, tall):
    H, W = img.shape[:2]; rng = np.random.default_rng(4); out = img.copy()
    for fx, fy, size, tilt, blur, op in TALL if tall else WIDE:
        a = seed(size * H, tilt, rng); n = a.shape[0]; X, Y = int(fx * W - n / 2), int(fy * H - n / 2)
        layer = np.zeros((H, W)); x0, y0, x1, y1 = max(X, 0), max(Y, 0), min(X + n, W), min(Y + n, H); layer[y0:y1, x0:x1] = a[y0 - Y:y1 - Y, x0 - X:x1 - X]
        if blur: layer = gaussian_filter(layer, blur * H) * 1.15
        halo = gaussian_filter(layer, size * H * .22); halo = halo / max(halo.max(), 1e-6)
        out = 1 - (1 - out) * (1 - (.45 * op * halo)[..., None] * np.array([1, .97, .80]))
        lum = gaussian_filter(out[y0:y1, x0:x1] @ np.array([.2126, .7152, .0722]), 2).mean()
        dark = np.clip((lum - .90) / .06, 0, 1)                 # 밝은 하늘에서는 그늘진 선, 언덕 앞에서는 흰 선
        m = np.clip(layer * op, 0, 1)[..., None]
        out = out * (1 - m) + m * ((1 - dark) * np.array([1, 1, .95]) + dark * out * np.array([.62, .78, .62]))
    return out
