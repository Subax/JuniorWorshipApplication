"""'캐릭터' 시상식 영상 세 편. 앱의 새싹이와 양 친구가 언덕에서 함께 뛴다.

PYTHONPATH=<bpy가 있는 곳> python3.13 friends.py <작업 폴더> [--small]
"""

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import bpy  # noqa: E402
import finish  # noqa: E402
import gate  # noqa: E402
from mathutils import Matrix, Vector, noise  # noqa: E402
from PIL import Image  # noqa: E402

FPS = 24
SMALL = "--small" in sys.argv
W, H = (480, 270) if SMALL else (960, 540)
OUT = (W, H) if SMALL else (1280, 720)  # 부드러운 그림이라 작게 그려 키우고, 색종이는 큰 그림 위에 선명하게 뿌린다.
FRAMES = {"open": 192, "stage": 96, "end": 72}
BEAT = 0.5


def clay(name: str, color, rough: float = 0.55, bump: float = 0.0, scale: float = 6):
    made = gate.material(name, [v**2.2 for v in color], rough=rough, bump=bump, scale=scale)
    shade = next(n for n in made.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shade.inputs["Subsurface Weight"].default_value = 0.0
    shade.inputs["Sheen Weight"].default_value = 0.25
    return made


def ball(at, size, look, detail: int = 32):
    rings = [(math.sin(math.pi * k / detail), -math.cos(math.pi * k / detail)) for k in range(detail + 1)]
    made = gate.lathe((0, 0, 0), [(max(r, 0.0), z) for r, z in rings], look, detail * 2)
    made.matrix_world = Matrix.Translation(at) @ Matrix.Diagonal((*size, 1))
    return made


def tube(points, radius: float, look):
    data = bpy.data.curves.new("tube", "CURVE")
    data.dimensions, data.bevel_depth, data.bevel_resolution = "3D", radius, 6
    line = data.splines.new("NURBS")
    line.points.add(len(points) - 1)
    line.use_endpoint_u, line.order_u = True, 3
    for point, at in zip(line.points, points):
        point.co = (*at, 1)
    data.materials.append(look)
    data.use_fill_caps = True
    thing = bpy.data.objects.new("tube", data)
    bpy.context.scene.collection.objects.link(thing)
    return thing


def tie(parts, name: str):
    holder = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(holder)
    bpy.context.view_layer.update()
    for part in parts:
        world = part.matrix_world.copy()
        part.parent = holder
        part.matrix_world = world
    return holder


def eyes(x: float, y: float, z: float, wide: float, size: float, dark, shine) -> list:
    made = []
    for side in (-1, 1):
        made.append(ball((side * wide + x, y, z), (size, size * 0.5, size * 1.15), dark, 20))
        made.append(ball((side * wide + x - size * 0.3, y - size * 0.46, z + size * 0.42), (size * 0.3, size * 0.16, size * 0.3), shine, 12))
    return made


def build_sprout() -> dict:
    """교재의 새싹이와 같은 생김새: 밝은 몸, 두 잎, 분홍 볼."""
    body, light, deep = clay("body", (1.0, 0.89, 0.68)), clay("leaf", (0.36, 0.80, 0.36), 0.4), clay("stem", (0.13, 0.52, 0.22), 0.45)
    foot, cheek, dark, shine, mouth = clay("foot", (0.85, 0.63, 0.37)), clay("cheek", (1.0, 0.62, 0.55)), clay("dark", (0.20, 0.13, 0.08), 0.15), clay("shine", (1, 1, 1), 0.2), clay("mouth", (0.76, 0.30, 0.22))
    parts = [gate.lathe((0, 0, 0.16), [(1.0 * math.sin(math.pi * t) ** 0.72 * (1.02 - 0.16 * t), 1.9 * (1 - math.cos(math.pi * t)) / 2) for t in [k / 40 for k in range(41)]], body, 64)]
    parts += eyes(0, -0.90, 1.12, 0.36, 0.12, dark, shine)
    parts += [ball((side * 0.60, -0.76, 0.86), (0.16, 0.07, 0.12), cheek, 20) for side in (-1, 1)]
    parts += [ball((0, -0.955, 0.86), (0.15, 0.06, 0.10), mouth, 20), ball((0, -0.965, 0.94), (0.19, 0.07, 0.06), body, 20)]
    parts += [ball((side * 0.36, -0.12, 0.10), (0.24, 0.32, 0.14), foot, 20) for side in (-1, 1)]
    arms = []
    for side in (-1, 1):
        arm = tie([ball((0, 0, 0.26), (0.13, 0.13, 0.34), body, 20)], "arm")
        arm.location = (side * 0.86, -0.10, 0.98)
        arms.append(arm)
    crown = [tube([(0, 0, 0), (0.02, 0, 0.25), (0, 0, 0.5)], 0.06, deep)]
    for side, look in ((-1, light), (1, deep)):
        blade = gate.leaf((0, 0, 0.42), 0.98, side, look, 1.35)
        blade.modifiers["solid"].thickness = 0.06
        crown.append(blade)
    top = tie(crown, "crown")
    top.location = (0, 0, 2.02)
    return {"body": tie([*parts, *arms, top], "sprout"), "arms": arms, "top": top}


def build_sheep() -> dict:
    wool, face, dark, shine, cheek, hoof = clay("wool", (0.99, 0.97, 0.93), 0.9, 0.5, 9), clay("face", (0.98, 0.84, 0.72)), clay("dark2", (0.20, 0.13, 0.08), 0.15), clay("shine2", (1, 1, 1), 0.2), clay("cheek2", (1.0, 0.62, 0.55)), clay("hoof", (0.42, 0.30, 0.24))
    parts = [ball((0, 0, 1.02), (0.86, 0.80, 0.78), wool)]
    golden = math.pi * (3 - math.sqrt(5))
    for i in range(70):
        z = 1 - 2 * (i + 0.5) / 70
        r = math.sqrt(1 - z * z)
        x, y = r * math.cos(i * golden), r * math.sin(i * golden)
        if y < -0.80 and abs(x) < 0.45:
            continue
        size = 0.25 + 0.05 * math.sin(i * 7)
        parts.append(ball((x * 0.84, y * 0.76, 1.02 + z * 0.76), (size, size, size), wool, 16))
    parts += [ball((side * 0.36, 0.0, 0.16), (0.17, 0.20, 0.24), hoof, 20) for side in (-1, 1)]
    head = [ball((0, -0.10, 0.0), (0.52, 0.42, 0.50), face)]
    head += eyes(0, -0.49, 0.06, 0.20, 0.085, dark, shine)
    head += [ball((side * 0.34, -0.42, -0.13), (0.10, 0.05, 0.075), cheek, 16) for side in (-1, 1)]
    head += [ball((0, -0.53, -0.08), (0.055, 0.035, 0.04), cheek, 16), tube([(-0.10, -0.50, -0.19), (0, -0.52, -0.25), (0.10, -0.50, -0.19)], 0.018, dark)]
    for i in range(13):
        angle = i / 13 * math.tau
        head.append(ball((0.34 * math.cos(angle), -0.02 + 0.22 * math.sin(angle), 0.44 + 0.04 * math.sin(i * 5)), (0.19, 0.19, 0.18), wool, 16))
    head.append(ball((0, -0.04, 0.56), (0.30, 0.26, 0.20), wool, 16))
    ears = []
    for side in (-1, 1):
        ear = tie([ball((side * 0.22, 0, -0.02), (0.25, 0.09, 0.12), face, 20)], "ear")
        ear.location = (side * 0.46, -0.06, 0.12)
        ears.append(ear)
    top = tie([*head, *ears], "head")
    top.location = (0, -0.52, 1.52)
    arms = []
    for side in (-1, 1):
        arm = tie([ball((0, 0, 0.24), (0.14, 0.14, 0.30), wool, 16), ball((0, 0, 0.52), (0.12, 0.12, 0.12), hoof, 16)], "arm")
        arm.location = (side * 0.84, -0.22, 1.10)
        arms.append(arm)
    return {"body": tie([*parts, *arms, top], "sheep"), "arms": arms, "top": top, "ears": ears}


def build_place(scene) -> None:
    grass, far1, far2 = clay("grass", (0.47, 0.80, 0.36), 0.9, 0.6, 7), clay("hill", (0.58, 0.85, 0.46), 0.95), clay("hill2", (0.70, 0.90, 0.62), 0.95)

    def ground(x: float, y: float) -> float:
        return 0.10 * math.sin(x * 0.5 + 1) * min(1, abs(y) / 4) + (max(0, y - 3) * -0.10) - 0.012 * max(0, abs(x) - 3) ** 2

    n = 120
    spots = [(-14 + 28 * i / n, -7 + 20 * j / n) for j in range(n + 1) for i in range(n + 1)]
    gate.mesh("ground", [(x, y, ground(x, y)) for x, y in spots], [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i) for j in range(n) for i in range(n)], grass, smooth=True)
    for x, y, z, size, look in ((-13, 24, -9.5, 13, far1), (11, 27, -10.5, 14, far1), (-2, 40, -14, 19, far2), (24, 42, -13, 20, far2), (-27, 44, -14, 21, far2)):
        ball((x, y, z), (size * 1.35, size, size), look, 48)
    petals = [clay("p1", (1, 1, 1)), clay("p2", (1.0, 0.80, 0.33)), clay("p3", (1.0, 0.62, 0.66))]
    heart = clay("heart", (1.0, 0.74, 0.22))
    rng = np.random.default_rng(6)
    for k in range(46):
        x, y = rng.uniform(-7.5, 7.5), rng.uniform(-3.4, 5)
        if abs(abs(x) - 2.2) < 1.4 and abs(y) < 1.4:
            continue
        look, size, z = petals[k % 3], rng.uniform(0.09, 0.14), ground(x, y) + 0.16
        for turn in range(5):
            a = turn / 5 * math.tau + k
            ball((x + size * math.cos(a), y - 0.02, z + size * math.sin(a)), (size * 0.62, 0.03, size * 0.62), look, 10)
        ball((x, y - 0.05, z), (size * 0.5, 0.04, size * 0.5), heart, 10)
        tube([(x, y, z - 0.2), (x, y, z)], 0.015, grass)
    white = clay("cloud", (1, 1, 1), 1)
    for x, y, z, size in ((-15, 34, 15.5, 1.7), (16.5, 36, 17.5, 2.0), (3, 46, 25, 1.8)):
        for dx, dz, s in ((0, 0, 1), (1.2, -0.15, 0.8), (-1.2, -0.2, 0.75), (0.5, 0.5, 0.8), (-0.5, 0.35, 0.7), (2.1, -0.4, 0.5), (-2.0, -0.4, 0.5)):
            ball((x + dx * size, y, z + dz * size), (s * size, s * size * 0.8, s * size * 0.8), white, 20)
    # 하늘: 위는 맑은 파랑, 아래는 따뜻한 노랑
    ys = np.linspace(1, -1, 128)[:, None, None]
    top, low = np.array([0.13, 0.47, 0.95]), np.array([1.0, 0.95, 0.78])
    picture = low + (top - low) * np.clip(ys * 4.6, 0, 1) ** 0.8
    gate.surroundings(scene, np.repeat(picture, 256, 1), 0.92)
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    scene.collection.objects.link(sun)
    sun.data.energy, sun.data.angle, sun.data.color = 3.2, 0.18, (1.0, 0.92, 0.78)
    sun.matrix_world = Vector((-0.55, -0.75, 0.95)).to_track_quat("Z", "Y").to_matrix().to_4x4()


def hop(t: float, high: float) -> tuple[float, float]:
    """한 박의 (높이, 찌그러짐). 0에서 0.24까지는 바닥에서 웅크린다."""
    t %= 1.0
    if t < 0.24:
        return 0.0, -0.17 * math.sin(math.pi * t / 0.24)
    u = (t - 0.24) / 0.76
    return high * 4 * u * (1 - u), 0.10 * math.sin(math.pi * min(1, u * 2.2)) if u < 0.45 else 0.05 * (1 - u)


def pose(friend: dict, *, x: float, beat: float, high: float, lean: float, wave: float, y: float = 0, cheer: float = 0.0, turn: float = 0.0) -> None:
    z, squash = hop(beat, high)
    body = friend["body"]
    body.location = (x, y, z)
    body.rotation_euler = (0, lean * math.sin(math.pi * beat), turn)
    body.scale = (1 - squash * 0.55, 1 - squash * 0.55, 1 + squash)
    for side, arm in zip((-1, 1), friend["arms"]):
        swing = 0.55 * math.sin(math.pi * beat * 2 + (0 if side < 0 else math.pi * wave))
        down = 2.35 - 0.45 * abs(math.sin(math.pi * beat))
        arm.rotation_euler = (0.25, side * ((1 - cheer) * down + cheer * (0.55 + 0.35 * swing)), 0)
    lag = 0.16 * math.sin(math.pi * (beat - 0.22))
    friend["top"].rotation_euler = (0.12 * math.sin(math.tau * beat), lag, 0)
    for side, ear in zip((-1, 1), friend.get("ears", [])):
        ear.rotation_euler = (0, side * (0.30 + 0.5 * math.sin(math.tau * (beat - 0.12))), 0)


def smooth(a: float, b: float, v: float) -> float:
    v = min(1.0, max(0.0, (v - a) / (b - a)))
    return v * v * (3 - 2 * v)


def act(name: str, frame: int, one: dict, two: dict) -> None:
    t = frame / FPS
    beat = t / BEAT
    if name == "open":  # 양옆에서 뛰어와 제자리에 선다.
        come = smooth(-0.6, 3.0, t)
        pose(one, x=-9.6 + 7.4 * come, beat=beat, high=1.15 - 0.6 * come, lean=0.08, wave=1, turn=0.7 * (1 - smooth(2.4, 3.2, t)), cheer=smooth(2.7, 3.2, t) * (1 - smooth(3.6, 4.0, t)))
        come = smooth(-0.2, 3.3, t)
        pose(two, x=9.6 - 7.4 * come, beat=beat + 1, high=1.05 - 0.5 * come, lean=0.08, wave=1, turn=-0.7 * (1 - smooth(2.6, 3.4, t)), cheer=smooth(2.9, 3.4, t) * (1 - smooth(3.6, 4.0, t)))
    elif name == "stage":
        pose(one, x=-2.2, beat=beat, high=0.55, lean=0.08, wave=1)
        pose(two, x=2.2, beat=beat + 1, high=0.55, lean=0.08, wave=1)
    else:
        joy = smooth(0.0, 0.5, t) * (1 - smooth(2.5, 3.0, t))
        pose(one, x=-2.2 + 0.4 * joy, beat=beat, high=0.55 + 1.0 * joy, lean=0.08, wave=1 - joy, cheer=joy, turn=0.3 * joy)
        pose(two, x=2.2 - 0.4 * joy, beat=beat + 1, high=0.55 + 0.9 * joy, lean=0.08, wave=1 - joy, cheer=joy, turn=-0.3 * joy)


COLORS = np.array([(0.36, 0.80, 0.36), (1.0, 0.80, 0.25), (1.0, 0.52, 0.55), (0.35, 0.68, 0.98), (1, 1, 1), (0.72, 0.55, 0.95)])


def confetti(image: np.ndarray, t: float, *, burst: bool, seed: int, count: int) -> np.ndarray:
    """4초마다 이어지는 색종이, 또는 양옆에서 한 번 터지는 색종이."""
    from PIL import ImageDraw

    rng = np.random.default_rng(seed)
    w2, h2 = OUT[0] * 2, OUT[1] * 2
    big = Image.fromarray(image).resize((w2, h2), Image.Resampling.BICUBIC)
    pen = ImageDraw.Draw(big)
    for n in range(count):
        a, b, c, d, e = rng.random(5)
        if burst:
            side = -1 if n % 2 else 1
            go = max(0.0, t - 0.1 - c * 0.25)
            if not go:
                continue
            slow = (1 - math.exp(-2.2 * go)) / 2.2
            x, y = 0.5 + side * (0.56 - (0.35 + 1.15 * a) * slow), 0.86 - (1.3 + 1.5 * b) * slow + 0.42 * go * go * (0.55 + 0.5 * d)
        else:
            x, y = a + 0.03 * math.sin(math.tau * (t / 4 * rng.integers(1, 3) + d)), (b + t / 4) % 1.0 * 1.2 - 0.1
        spin, tilt = math.tau * (t / 4 * rng.integers(1, 4) + e), math.cos(math.tau * (t / 4 * rng.integers(1, 5) + d))
        w, h = w2 * (0.0045 + 0.004 * c), w2 * 0.0055 * tilt
        color = COLORS[n % len(COLORS)] * (0.80 + 0.20 * abs(tilt))
        corners = [(x * w2 + u * w * math.cos(spin) - v * h * math.sin(spin), y * h2 + u * w * math.sin(spin) + v * h * math.cos(spin)) for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        pen.polygon(corners, fill=tuple(int(255 * v) for v in color))
    return np.asarray(big.resize(OUT, Image.Resampling.LANCZOS))


def main(work: Path) -> None:
    scene = gate.reset(6 if SMALL else 10, (W, H))
    scene.render.film_transparent = False
    build_place(scene)
    one, two = build_sprout(), build_sheep()
    scene.camera.location = (0, -13.5, 2.9)
    scene.camera.rotation_euler = (Vector((0, 0, 4.2)) - scene.camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera.data.lens = 30
    for name, total in FRAMES.items():
        folder = work / f"friends-{name}"
        folder.mkdir(parents=True, exist_ok=True)
        for f in range(total):
            if (folder / f"{f:04}.png").exists():
                continue
            dance = name == "stage" or (name == "open" and f >= 96)  # 만난 뒤에는 같은 춤을 춘다.
            source, shared = ("stage", f % 48) if dance else (name, f)  # 춤은 2초마다 같다. 색종이만 4초마다 이어진다.
            raw = work / f"friends-{source}-{shared:03}.npy"
            if not raw.exists():
                act(source, shared, one, two)
                np.save(raw, gate.shoot(scene)[..., :3].astype("f2"))
            image = finish.glow(np.load(raw).astype("f4"), bloom=0.05, start=1.2)
            image = np.clip(image * 0.98, 0, None)
            image = np.clip(image / (1 + np.maximum(0, image - 0.75) * 0.75), 0, 1) ** (1 / 2.2)
            t = f / FPS
            paper = confetti((image * 255 + 0.5).astype("u1"), t, burst=False, seed=2, count=54)
            if name != "stage":
                paper = confetti(paper, t - (2.9 if name == "open" else 0.0), burst=True, seed=5, count=150 if name == "end" else 60)
            Image.fromarray(paper).save(folder / "part.png", compress_level=1)
            (folder / "part.png").rename(folder / f"{f:04}.png")
            print("friends", name, f, flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
