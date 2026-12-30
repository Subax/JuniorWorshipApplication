"""철마다의 하늘, 햇살, 별, 꽃잎과 눈. python paint.py 이름 렌더링.png 나올파일.webp"""
import sys, os, numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, gaussian_filter1d
NAME, SRC, OUT = sys.argv[1:4]
def hexc(h): return np.array([int(h[i:i+2], 16) / 255 for i in (1, 3, 5)])
raw = np.asarray(Image.open(SRC).convert("RGBA")).astype(float) / 255; H, W = raw.shape[:2]; ar = W / H
land, cover = raw[..., :3], raw[..., 3:]; rng = np.random.default_rng(7)
x, y = np.meshgrid((np.arange(W) + .5) / H, (np.arange(H) + .5) / H)
mix = lambda a, b, t: a * (1 - t) + b * t
screen = lambda a, b: 1 - (1 - a) * (1 - b)
def fbm(sx, sy, seed, oct=5):
    r = np.random.default_rng(seed); o = np.zeros((H, W)); a = 1
    for k in range(oct): f = gaussian_filter(r.normal(size=(H, W)), (H * sy / 2 ** k, H * sx / 2 ** k), mode="wrap"); o += a * f / f.std(); a *= .55
    return o / 1.5
def grade(*stops):
    p = np.array([s[0] for s in stops]); c = np.array([hexc(s[1]) for s in stops]); return np.stack([np.interp(y, p, c[:, k]) for k in range(3)], -1)
S = {"spring": dict(sky=((0, "#CDEBF2"), (.16, "#E9F1F0"), (.30, "#FFEDEA"), (.40, "#FFF3DC")), sun=(.24, .20, "#FFF2CF", .8), cloud=("#FFFFFF", .85), ray=.45, sat=1.2),
     "sea": dict(sky=((0, "#8FD6F3"), (.18, "#BDE9F5"), (.32, "#E6F6EE"), (.40, "#FFF4DA")), sun=(.12, .14, "#FFF3C8", .95), cloud=("#FFFFFF", 1), ray=0, sat=1.08),
     "fall": dict(sky=((0, "#CFE6EA"), (.14, "#EAEBDD"), (.27, "#FFE9C4"), (.40, "#FFDDB4")), sun=(.26, .24, "#FFE2A0", .95), cloud=("#FFF6E6", .8), ray=.5, sat=1.15),
     "snow": dict(sky=((0, "#BFDDF5"), (.16, "#D8EAF8"), (.30, "#F3F1F2"), (.42, "#FFEEDC")), sun=(.26, .24, "#FFEBCB", .95), cloud=("#FFFFFF", .8), ray=.35, sat=1.25),
     "xmas": dict(sky=((0, "#4A67B8"), (.16, "#6C86CF"), (.30, "#A3A9E0"), (.44, "#E3C3DF")), sun=None, cloud=("#C9CDF3", .35), ray=0, sat=1.2),
     "camp": dict(sky=((0, "#4C5DB4"), (.15, "#7B7BCB"), (.29, "#C096CF"), (.42, "#FFC3B4")), sun=None, cloud=("#F6B9C9", .4), ray=0, sat=1.15)}[NAME]
sky = grade(*S["sky"]); c = fbm(.17, .018, {"spring": 3, "sea": 12, "fall": 5, "snow": 9, "xmas": 4, "camp": 6}[NAME])
veil = (np.clip((c - .1) / 2.0, 0, 1) ** 1.3 * np.clip(1.2 - y * 1.6, 0, 1))[..., None]
def spot(cx, cy, r, p=2.0): return np.exp(-(np.hypot(x - cx, y - cy) / r) ** p)[..., None]
if S["sun"]:
    sx, sy, sc, sp = S["sun"]; sx *= ar
    sky = mix(sky, hexc(sc), sp * spot(sx, sy, .40, 1.6)); sky = mix(sky, 1, .95 * spot(sx, sy, .10, 1.8))
sky = mix(sky, hexc(S["cloud"][0]), S["cloud"][1] * veil)
if NAME in ("xmas", "camp"):
    if NAME == "camp":                                              # 은하수
        t = (x * .55 + y * .83 - .62) / .10; band = np.exp(-(t ** 2)) * np.clip(1.1 - y * 2.6, 0, 1) * (.55 + .3 * fbm(.03, .03, 21)).clip(0, 1); sky = screen(sky, (band * .5)[..., None] * hexc("#CFC4FF"))
    star = np.zeros((H, W)); n = 900 if NAME == "camp" else 620
    for _ in range(n):
        px, py = rng.integers(2, W - 2), int(rng.random() ** 1.35 * H * .42); star[py, px] += rng.pareto(2.2) * .9 + .35
    fade = np.clip(1.15 - y * 2.5, 0, 1); k = H / 1050
    star = gaussian_filter(star, .75 * k) * 7 * k * k + gaussian_filter(np.where(star > 2.2, star, 0), 3.5 * k) * 16 * k * k; sky = screen(sky, np.clip(star * fade, 0, .95)[..., None] * hexc("#FFFBEA"))
if NAME == "camp":                                                   # 초승달
    mx, my, r = .17 * ar, .15, .046; d1 = np.hypot(x - mx, y - my); d2 = np.hypot(x - mx - r * .50, y - my + r * .30); e = 1.6 / H
    moon = np.clip((r - d1) / e, 0, 1) * np.clip((d2 - r * .92) / e, 0, 1); sky = screen(sky, .40 * spot(mx, my, .16, 1.3) * hexc("#FFE9C2")); sky = mix(sky, hexc("#FFF4D6"), moon[..., None])
# 땅
lum = land @ np.array([.2126, .7152, .0722]); g = np.clip(lum[..., None] + (land - lum[..., None]) * S["sat"], 0, 1)
if NAME == "xmas": g = g ** .94
if NAME in ("xmas", "camp"): lit = np.clip((np.minimum(g[..., 0], g[..., 1]) - g[..., 2] - .22) / .1, 0, 1)[..., None]; g = mix(g, hexc("#FFDF8E"), lit * .8)   # 등불은 레몬색 대신 호박색으로
if NAME == "camp": g = np.clip(g * 1.02 + .035, 0, 1) ** .88
if NAME == "camp":                                                   # 모닥불: 하얗게 날아간 불꽃에 색을 넣는다
    fx, fy = .523 * ar, .955; near = np.exp(-(((x - fx) / .034) ** 8 + ((y - .885) / .066) ** 8))
    hot = (near * np.clip((np.minimum(g[..., 0], g[..., 1]) - .72) / .12, 0, 1))[..., None]; pale = np.clip((g[..., 2:] - .55) / .4, 0, 1); up = np.clip((fy - y) / .13, 0, 1)[..., None]
    flame = mix(mix(hexc("#FFB03F"), hexc("#FF7F3A"), up), mix(hexc("#FFF6CE"), hexc("#FFD35E"), up), pale); g = mix(g, flame, hot)
img = sky * (1 - cover) + g * cover
def rays(cx, cy, amount, color, seed=7):
    ang = np.arctan2(y - cy, x - cx); r = np.random.default_rng(seed); p = r.normal(size=720); p = gaussian_filter1d(p, 5, mode="wrap") + 1.4 * gaussian_filter1d(p, 14, mode="wrap"); p = (p - p.min()) / np.ptp(p); d = np.hypot((x - cx) / 1.25, y - cy)
    return (np.clip(np.interp((ang + np.pi) / (2 * np.pi) * 720, np.arange(720), p) - .42, 0, 1) * np.clip(np.sin(np.clip(ang, 0, np.pi)), 0, 1) ** .5 * np.exp(-(d / .55) ** 1.5) * np.clip(d / .1, 0, 1) * amount)[..., None] * hexc(color)
if S["sun"]:
    img = screen(img, rays(sx, sy, S["ray"], S["sun"][2])); img = screen(img, .40 * spot(sx, sy, .45, 1.5) * hexc(S["sun"][2]))
if NAME == "xmas":                                                   # 베들레헴의 별
    sx, sy = .77 * ar, .13; dx, dy = np.abs(x - sx), np.abs(y - sy)
    ray = np.exp(-dx / .0022) * np.exp(-dy / .055) + np.exp(-dy / .0022) * np.exp(-dx / .038) + .5 * np.exp(-np.abs(dx - dy) / .002) * np.exp(-np.hypot(dx, dy) / .020)
    beam = np.exp(-dx / (.004 + .05 * np.clip(y - sy, 0, 1))) * np.exp(-np.clip(y - sy, 0, 9) / .20) * (y > sy) * .20
    img = screen(img, np.clip(ray + beam, 0, 1)[..., None] * hexc("#FFF3CF")); img = screen(img, (.95 * spot(sx, sy, .010) + .42 * spot(sx, sy, .055, 1.2) + .26 * spot(sx, sy, .22, 1.2)) * hexc("#FFE9B8"))
hi = np.clip(img - .74, 0, 1); img = screen(img, .55 * np.stack([gaussian_filter(hi[..., k], H * .02) for k in range(3)], -1))
# 바람에 날리는 것
def stamp(px, py, size, shape, color, blur, op, turn):
    global img
    n = max(8, int(size * H * 3)); q = 4; im = Image.new("L", (n * q, n * q)); d = ImageDraw.Draw(im); c, s = np.cos(turn), np.sin(turn)
    d.polygon([(n * q / 2 + size * H * q * (a * c - b * s), n * q / 2 + size * H * q * (a * s + b * c)) for a, b in shape], fill=255)
    a = np.asarray(im.resize((n, n), Image.LANCZOS)).astype(float) / 255; a = gaussian_filter(a, blur * H) if blur else a
    X, Y = int(px * W - n / 2), int(py * H - n / 2); x0, y0, x1, y1 = max(X, 0), max(Y, 0), min(X + n, W), min(Y + n, H)
    if x1 <= x0 or y1 <= y0: return
    m = (a[y0 - Y:y1 - Y, x0 - X:x1 - X] * op)[..., None]; img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - m) + m * hexc(color)
t = np.linspace(0, 2 * np.pi, 40)
def flutter(n, colors, size, shape):
    for _ in range(n):
        near = rng.random() ** 3; sq = rng.uniform(.35, 1); sh = [(a, b * sq) for a, b in shape]; px, py = rng.random(), rng.uniform(.04, .92)
        if .22 < px < .72 and rng.random() < .55: continue
        s = size * (.55 + 1.9 * near); stamp(px, py, s, sh, colors[rng.integers(len(colors))], .0004 + .006 * max(near - .45, 0), .92 - .35 * near, rng.uniform(0, 6.28))
if NAME == "spring": flutter(70, ("#FFC9D6", "#FFDCE5", "#F8B3C6", "#FFFFFF"), .0075, [(np.cos(k) * (1 - .16 * np.exp(-((k if k < np.pi else k - 2 * np.pi) / .35) ** 2)), np.sin(k) * .72) for k in t])
if NAME == "fall": flutter(34, ("#E8743A", "#F3A63C", "#D9552F", "#FFC85C"), .0105, [(np.cos(k), .46 * np.sin(k) * (1 - .35 * np.cos(k))) for k in t] )
if NAME in ("snow", "xmas"): flutter(260, ("#FFFFFF",), .0030, [(np.cos(k), np.sin(k)) for k in t])
if NAME == "camp":
    img = screen(img, (.42 * spot(fx, .90, .055, 1.5) + .22 * spot(fx, .93, .20, 1.4)) * hexc("#FFA04A"))
    for _ in range(26):
        px, py = rng.normal(.50, .16), rng.uniform(.62, .95); r = rng.uniform(.0012, .0026); img = screen(img, (.9 * spot(px * ar, py, r * 1.5) + .30 * spot(px * ar, py, r * 6)) * hexc("#FFE08A"))
img = np.clip(img + rng.normal(0, .004, (H, W, 1)), 0, 1)
im = Image.fromarray((img * 255 + .5).astype(np.uint8)); im.save(OUT, quality=88, method=6) if OUT.endswith("webp") else im.save(OUT)
print(NAME, im.size, os.path.getsize(OUT) // 1024, "KB")
