"""렌더링한 언덕에 하늘, 햇살, 홀씨를 그려 기본 배경을 만든다. python paint_hills.py 렌더링.png 나올파일.webp"""
import base64, io, os, sys
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, gaussian_filter1d
from seeds import plant
SRC, OUT = sys.argv[1], sys.argv[2]
def hexc(h): return np.array([int(h[i:i+2], 16) / 255 for i in (1, 3, 5)])
raw = np.asarray(Image.open(SRC).convert("RGBA")).astype(float) / 255
H, W = raw.shape[:2]; tall = H > W
land, cover = raw[..., :3], raw[..., 3:]
rng = np.random.default_rng(7)
x, y = np.meshgrid((np.arange(W) + .5) / H, (np.arange(H) + .5) / H); ar = W / H
mix = lambda a, b, t: a * (1 - t) + b * t
def fbm(sx, sy, seed, oct=5):
    r = np.random.default_rng(seed); o = np.zeros((H, W)); a = 1
    for k in range(oct):
        n = r.normal(size=(H, W)); f = gaussian_filter(n, (H * sy / 2 ** k, H * sx / 2 ** k), mode="wrap"); o += a * f / f.std(); a *= .55
    return o / 1.5
# 하늘
sunx, suny = (.30 * ar, .30) if not tall else (.24 * ar, .30)
hor = .38
t = np.clip(y / hor, 0, 1)[..., None]
sky = mix(hexc("#BFEBDD"), hexc("#EAF9E4"), np.clip(t * 1.5, 0, 1)); sky = mix(sky, hexc("#FFF6D4"), np.clip(t * 1.7 - .7, 0, 1))
d = np.hypot((x - sunx) / 1.25, y - suny)
sky = mix(sky, hexc("#FFF1BE"), (.95 * np.exp(-(d / .42) ** 1.6))[..., None]); sky = mix(sky, np.ones(3), (.92 * np.exp(-(d / .13) ** 1.7))[..., None])
# 옅게 흐르는 구름
c = fbm(.17, .018, 3); veil = np.clip((c - .15) / 2.2, 0, 1) ** 1.3 * np.clip(1.15 - y / hor * .7, 0, 1)
cloud = mix(hexc("#FFFFFF"), hexc("#FFF3CF"), np.exp(-(d / .5) ** 2)[..., None])
sky = mix(sky, cloud, (.75 * veil)[..., None])
# 땅의 색을 맑게
lum = land @ np.array([.2126, .7152, .0722])
sat = np.clip(lum[..., None] + (land - lum[..., None]) * 1.42, 0, 1)
over = np.clip(sat[..., 0] * 1.22 - sat[..., 1], 0, 1); sat[..., 0] -= .62 * over; sat[..., 1] += .62 * over; sat[..., 2] -= .1 * over
g = np.clip(sat, 0, 1) ** .92
img = sky * (1 - cover) + g * cover
# 해에서 퍼지는 빛과 능선의 번짐
ang = np.arctan2(y - suny, x - sunx); prof = rng.normal(size=720); prof = gaussian_filter1d(prof, 5, mode="wrap") + .7 * gaussian_filter1d(prof, 14, mode="wrap") * 2
prof = (prof - prof.min()) / np.ptp(prof); ray = np.interp((ang + np.pi) / (2 * np.pi) * 720, np.arange(720), prof)
ray = np.clip(ray - .42, 0, 1) * np.clip(np.sin(np.clip(ang, 0, np.pi)), 0, 1) ** .5 * np.exp(-(d / .55) ** 1.5) * np.clip(d / .1, 0, 1)
img = 1 - (1 - img) * (1 - (ray * .75)[..., None] * hexc("#FFF0B4"))
glow = np.exp(-(d / .5) ** 1.5) * .5
img = 1 - (1 - img) * (1 - glow[..., None] * hexc("#FFE9A0"))
hi = np.clip(img - .72, 0, 1); bloom = np.stack([gaussian_filter(hi[..., k], H * .02) for k in range(3)], -1); img = 1 - (1 - img) * (1 - bloom * .55)
img = plant(img, tall).clip(0, 1)

# 화면에서는 대표 색 위에 screen으로 겹친다. 기본 연두(#5BC55B)에서 위의 그림이 그대로 나오도록 더할 빛만 남긴다.
light = (1 - (1 - img) / (1 - hexc("#5BC55B"))).clip(0, 1)
art = Image.fromarray((light * 255 + np.random.default_rng(1).uniform(0, 1, (H, W, 1))).clip(0, 255).astype(np.uint8)); art.save(OUT, quality=90, method=6)
small = 26 if tall else 40; tiny = io.BytesIO(); art.resize((small, round(small * H / W)), Image.BOX).save(tiny, "WEBP", quality=60, method=6)
print(OUT, art.size, os.path.getsize(OUT) // 1024, "KB")
print("style.css에 넣을 작은 미리보기: data:image/webp;base64," + base64.b64encode(tiny.getvalue()).decode())
