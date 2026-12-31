"""아침 골짜기: 들꽃 언덕, 호수, 언덕 위 예배당, 먼 산. python valley.py 구도 너비 높이 표본수 하늘.png 나올파일.npy"""
import math
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from views import VIEWS

VIEW, W, H, SPP, SKY, OUT = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6]
LOOK = VIEWS[VIEW]
LAKE = -31.0
# 해가 있는 쪽. 하늘 그림의 해와 같은 자리다.
SUN = Vector(((LOOK["sun"][0] - 0.5) * 2 * LOOK["half"], 1.0, (LOOK["horizon"] - LOOK["sun"][1]) * 2 * LOOK["half"] * H / W)).normalized()

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
rng = np.random.default_rng(11)


def rgb(code: str) -> tuple[float, ...]:
    parts = [int(code[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts) + (1.0,)


def smooth(v, low, high):
    t = np.clip((v - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


class Waves:
    """어디서나 같은 값을 주는 부드러운 높낮이."""

    def __init__(self, seed: int, size: float, count: int = 14) -> None:
        r = np.random.default_rng(seed)
        angle, k = r.uniform(0, 6.28, count), 6.28 / (size * r.uniform(0.6, 1.9, count))
        self.kx, self.ky, self.p, self.a = np.cos(angle) * k, np.sin(angle) * k, r.uniform(0, 6.28, count), r.uniform(0.5, 1, count)

    def __call__(self, x, y):
        out = sum(a * np.sin(kx * x + ky * y + p) for kx, ky, p, a in zip(self.kx, self.ky, self.p, self.a))
        return out / math.sqrt(len(self.a) / 2)


rolling, bumps, drift, shore, fields = Waves(5, 260), Waves(6, 17), Waves(7, 5), Waves(8, 90), Waves(9, 60)
SX, SY = LOOK["spur"]


def land(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    z = -30 * (1 - np.exp(-np.maximum(y, 0) / 75)) + 0.35 * bumps(x, y) * smooth(y, 2, 40)
    z = z + 0.5 * smooth(np.abs(x) / (0.6 + y * LOOK["half"]), 0.35, 1.0) * np.exp(-y / 5)
    # 호수: 가장자리가 들쭉날쭉한 긴 물
    water = ((x + 40 + 0.10 * (y - 260)) / 210) ** 2 + ((y - 270) / 155) ** 2 + 0.14 * shore(x, y)
    z = np.where(y > 60, z - 9 * smooth(1 - water, -0.05, 0.4), z)
    # 예배당이 있는 언덕
    z = z + 27 * np.exp(-(((x - SX) / 46) ** 2 + ((y - SY) / 44) ** 2) ** 1.25) + 7 * np.exp(-(((x - SX - 70) / 60) ** 2 + ((y - SY - 30) / 70) ** 2))
    # 왼쪽 물가의 숲
    z = z + 13 * np.exp(-(((x + 165) / 60) ** 2 + ((y - 175) / 60) ** 2))
    # 호수 건너 언덕
    away = smooth(y, 400, 900)
    return z + away * (42 + 26 * rolling(x, y)) + smooth(y, 380, 460) * (7 + 3 * shore(x, y))


# 앞 언덕에서 예배당까지 굽어 가는 길
_way = {
    "wide": [(1.0, 2.5), (1.3, 5), (2.6, 10), (3.0, 20), (7.0, 35), (15, 55), (30, 85), (36, 112), (50, 140), (66, 152), (68, 158)],
    "tall": [(1.0, 2.5), (1.3, 5), (2.6, 10), (3.0, 20), (4.5, 35), (5.0, 55), (13, 85), (24, 108), (15, 132), (25, 150), (27, 158)],
}[VIEW]
_way = np.array(_way, float)


def _curve() -> np.ndarray:
    at = np.linspace(0, len(_way) - 1, 400)
    i = np.clip(at.astype(int), 0, len(_way) - 2)
    f = (at - i)[:, None]
    p = np.vstack([2 * _way[0] - _way[1], _way, 2 * _way[-1] - _way[-2]])
    a, b, c, d = p[i], p[i + 1], p[i + 2], p[i + 3]
    return 0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f**2 + (3 * b - a - 3 * c + d) * f**3)


PATH = _curve()


def path_width(y):
    return 0.42 + 0.022 * y


def from_path(x, y):
    """길 가운데까지의 거리."""
    x, y = np.asarray(x, float).ravel(), np.asarray(y, float).ravel()
    out = np.full(len(x), 1e9)
    near = y < SY + 5
    for k in range(0, near.sum(), 200_000):
        pick = np.flatnonzero(near)[k : k + 200_000]
        out[pick] = np.sqrt(((x[pick, None] - PATH[None, ::3, 0]) ** 2 + (y[pick, None] - PATH[None, ::3, 1]) ** 2).min(1))
    return out


# ── 만들기 도우미
def mesh(name, co, faces, material, smooth_shade=True, **values):
    co, faces = np.asarray(co, np.float32), np.asarray(faces, np.int32)
    k = faces.shape[1]
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co)); me.vertices.foreach_set("co", co.ravel())
    me.loops.add(faces.size); me.loops.foreach_set("vertex_index", faces.ravel())
    me.polygons.add(len(faces)); me.polygons.foreach_set("loop_start", np.arange(0, faces.size, k, dtype=np.int32))
    me.update(calc_edges=True)
    if smooth_shade:
        me.shade_smooth()
    for key, value in values.items():
        me.attributes.new(key, "FLOAT", "POINT").data.foreach_set("value", np.asarray(value, np.float32).ravel())
    if material:
        me.materials.append(material)
    return me


def put(me, at=(0, 0, 0), size=1.0, turn=0.0):
    ob = bpy.data.objects.new(me.name, me)
    scene.collection.objects.link(ob)
    ob.location, ob.scale, ob.rotation_euler = at, (size,) * 3, (0, 0, turn)
    return ob


def sow(name, kinds, x, y, size, lean=0.12, sink=0.0):
    """같은 모양을 자리마다 놓는다. 바람은 왼쪽에서 오른쪽으로 분다."""
    which = rng.integers(len(kinds), size=len(x))
    z = land(x, y) - sink * size
    for k, parts in enumerate(kinds):
        pick = which == k
        n = pick.sum()
        if not n:
            continue
        turn = rng.uniform(0, 6.28, n)
        up = np.stack([rng.normal(lean * 0.6, lean, n), rng.normal(0, lean, n), np.ones(n)], 1)
        up /= np.linalg.norm(up, axis=1)[:, None]
        a = np.stack([np.cos(turn), np.sin(turn), np.zeros(n)], 1)
        a -= up * (a * up).sum(1)[:, None]
        a /= np.linalg.norm(a, axis=1)[:, None]
        b = np.cross(up, a)
        at, s = np.stack([x[pick], y[pick], z[pick]], 1), (size[pick] / 2)[:, None]
        co = np.stack([at - a * s - b * s, at + a * s - b * s, at + a * s + b * s, at - a * s + b * s], 1).reshape(-1, 3)
        for part in parts if isinstance(parts, tuple) else (parts,):
            holder = put(mesh(f"{name}{k}", co, np.arange(4 * n).reshape(-1, 4), None))
            holder.instance_type, holder.use_instance_faces_scale = "FACES", True
            holder.show_instancer_for_render = False
            put(part).parent = holder


class Paint:
    """재질 하나."""

    def __init__(self, name):
        self.mat = bpy.data.materials.new(name)
        self.mat.use_nodes = True
        self.nodes, self.links = self.mat.node_tree.nodes, self.mat.node_tree.links
        self.nodes.clear()

    def node(self, kind, inputs=(), out=0, **options):
        n = self.nodes.new("ShaderNode" + kind)
        for key, value in options.items():
            setattr(n, key, value)
        for key, value in dict(inputs).items():
            self.set(n.inputs[key], value)
        return n.outputs[out]

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.links.new(value, socket)
        elif value is not None:
            socket.default_value = rgb(value) if isinstance(value, str) else value

    def math(self, op, a, b=0.0, clamp=False):
        return self.node("Math", {0: a, 1: b}, operation=op, use_clamp=clamp)

    def attr(self, name):
        return self.node("Attribute", out="Fac", attribute_name=name)

    def ramp(self, value, *stops):
        color = self.node("ValToRGB", {0: value})
        band = color.node.color_ramp
        band.interpolation = "EASE"
        while len(band.elements) < len(stops):
            band.elements.new(0.5)
        for element, (at, code) in zip(band.elements, stops):
            element.position, element.color = at, rgb(code)
        return color

    def mix(self, share, a, b, kind="MIX"):
        return self.node("Mix", {0: share, 6: a, 7: b}, out=2, data_type="RGBA", blend_type=kind)

    def noise(self, scale, detail=4, stretch=(1, 1, 1)):
        at = self.node("NewGeometry", out="Position")
        at = self.node("Mapping", {"Vector": at, "Scale": stretch})
        return self.node("TexNoise", {"Vector": at, "Scale": scale, "Detail": detail})

    def solid(self, color, rough=0.75, spec=0.2, sheen=0.0, normal=None):
        return self.node("BsdfPrincipled", {"Base Color": color, "Roughness": rough, "Specular IOR Level": spec, "Sheen Weight": sheen, "Sheen Tint": "#FFF2B8", "Normal": normal})

    def leaf(self, color, glow, share=0.55):
        """햇빛이 비치는 얇은 잎과 꽃잎."""
        return self.node("MixShader", {0: share, 1: self.solid(color, 0.55, 0.3), 2: self.node("BsdfTranslucent", {0: glow})})

    def done(self, shader, haze=1.0):
        """멀수록, 물가에 가까울수록 아침 안개에 잠긴다. 해 쪽 안개는 금빛이다."""
        far = self.node("CameraData", out="View Distance")
        at = self.node("SeparateXYZ", {0: self.node("NewGeometry", out="Position")}, out=2)
        thin = self.math("POWER", self.math("DIVIDE", far, 1900), 0.80)
        low = self.math("EXPONENT", self.math("DIVIDE", self.math("SUBTRACT", LAKE, at), 7.0))
        low = self.math("MULTIPLY", low, self.math("MULTIPLY", self.math("SUBTRACT", self.math("DIVIDE", far, 420), 0.24, True), 0.62))
        keep = self.math("EXPONENT", self.math("MULTIPLY", self.math("ADD", thin, low), -haze))
        look = self.node("NewGeometry", out="Incoming")
        toward = self.node("VectorMath", {0: look, 1: tuple(-SUN)}, out="Value", operation="DOT_PRODUCT")
        warm = self.math("POWER", self.math("MAXIMUM", toward, 0.0), 9)
        cool = self.mix(self.math("DIVIDE", far, 1100, True), "#D6E8C0", "#A9C8F0")  # 가까운 그늘은 풀빛, 먼 곳은 하늘빛
        color = self.mix(warm, cool, "#FFF0CE")
        fog = self.node("Emission", {0: color, 1: 0.96})
        seen = self.node("MixShader", {0: keep, 1: fog, 2: shader})
        end = self.nodes.new("ShaderNodeOutputMaterial")
        self.links.new(seen, end.inputs[0])
        return self.mat


# ── 땅
NX, NY = (1100, 1700) if W > 900 else (700, 1100)
v = np.linspace(0, 1, NY)
ys = 0.3 + 1250 * v**3.2 + 14 * v
u = np.linspace(-1, 1, NX)
X = u[None, :] * (5 + ys[:, None] * 0.95)
Y = np.repeat(ys[:, None], NX, 1)
Z = land(X, Y)
grid = np.arange((NY - 1) * NX).reshape(NY - 1, NX)[:, :-1].ravel()
quads = np.stack([grid, grid + 1, grid + NX + 1, grid + NX], 1)
way = from_path(X, Y).reshape(X.shape)
width = path_width(Y)
p = Paint("land")
tone = p.math("ADD", p.math("MULTIPLY", p.attr("tone"), 0.22), 0.5, True)
speck = p.noise(1.4, 5)
grass = p.ramp(p.math("ADD", tone, p.math("MULTIPLY", p.math("SUBTRACT", speck, 0.5), 0.5), True), (0, "#3A8350"), (0.4, "#5C9F54"), (0.72, "#8DBB60"), (1, "#CDD283"))
ground = p.mix(p.attr("path"), grass, p.ramp(p.noise(6, 5), (0.3, "#B99F74"), (0.7, "#D8C196")))
bump = p.node("Bump", {"Strength": 0.6, "Distance": 0.35, "Height": p.noise(2.2, 6)})
put(mesh("land", np.stack([X, Y, Z], -1).reshape(-1, 3), quads, p.done(p.solid(ground, 0.85, 0.1, 0.35, bump)), tone=fields(X * 0.6, Y), path=1 - smooth(way / width, 0.75, 1.25)))

# ── 물: 하늘 그림이 비친다
p = Paint("lake")
ripple = p.node("Bump", {"Strength": 0.55, "Distance": 0.30, "Height": p.noise(0.42, 4, (1, 3.2, 1))})
deep = p.solid("#2C9CB4", 0.3, 0.6, normal=ripple)
gloss = p.node("BsdfGlossy", {0: "#E4F5FF", "Roughness": 0.16, "Normal": ripple})
water = p.node("MixShader", {0: 0.66, 1: deep, 2: gloss})
put(mesh("lake", [(-900, 60, LAKE), (900, 60, LAKE), (900, 620, LAKE), (-900, 620, LAKE)], [(0, 1, 2, 3)], p.done(water, 0.4)))


# ── 먼 산
def lattice(x, y, seed):
    """격자의 난수를 부드럽게 이은 무늬. -1에서 1."""
    grid = np.random.default_rng(seed).uniform(-1, 1, (64, 64))
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - i, y - j
    fx, fy = fx**3 * (fx * (fx * 6 - 15) + 10), fy**3 * (fy * (fy * 6 - 15) + 10)
    at = lambda a, b: grid[(i + a) % 64, (j + b) % 64]
    return (at(0, 0) * (1 - fx) + at(1, 0) * fx) * (1 - fy) + (at(0, 1) * (1 - fx) + at(1, 1) * fx) * fy


def ridge(name, y, base, peaks, colors, steep=0.62, foot=60):
    """봉우리를 하나씩 놓아 이은 산줄기. peaks는 (그림 속 가로 비율, 꼭대기의 세로 비율, 앞뒤로 물러난 거리)."""
    nx, ny = (1900, 520) if W > 900 else (1100, 300)
    wide = LOOK["half"] * 1.25
    gx, gy = np.meshgrid(np.linspace(-wide, wide, nx) * y, np.linspace(-0.34, 0.16, ny) * y)
    size = y * 0.10
    rough = lambda k, n: lattice(gx / size * k + 13 * n, gy / size * k + 7 * n, 70 + n)
    wx = gx + size * (0.55 * rough(0.9, 1) + 0.24 * rough(2.3, 2) + 0.10 * rough(5.5, 3))
    wy = gy + size * (0.55 * rough(0.9, 4) + 0.24 * rough(2.3, 5) + 0.10 * rough(5.5, 6))
    lift = np.full_like(gx, 0.0)
    for k, (fx, fy, back) in enumerate(peaks):
        px = (fx - 0.5) * 2 * LOOK["half"] * y
        high = (LOOK["horizon"] - fy) * 2 * LOOK["half"] * H / W * y - base
        dx, dy = wx - px, wy - back * y
        away, angle = np.hypot(dx, dy), np.arctan2(dy, dx)
        # 꼭대기에서 갈라져 내려오는 등줄기와 골
        spine = np.abs(lattice(angle * 1.75 + 5 * k + 40, away / size * 0.55 + 9 * k, 90 + k)) + 0.5 * np.abs(lattice(angle * 4.1 + 5 * k + 40, away / size * 1.1, 91 + k))
        fall = away * steep * (0.72 + 0.62 * spine)
        lift = np.maximum(lift, high - fall)
    lift = lift + size * 0.05 * (rough(4, 7) + 0.5 * rough(9, 8) + 0.25 * rough(19, 9)) * smooth(lift, 0, size)
    lift = np.where(lift < foot, foot * np.exp((lift - foot) / foot), lift)
    p = Paint(name)
    slope = p.node("SeparateXYZ", {0: p.node("NewGeometry", out="Normal")}, out=2)
    value = p.math("ADD", p.math("MULTIPLY", slope, 0.42), p.math("MULTIPLY", p.attr("high"), 0.55), True)
    rock = p.ramp(p.math("ADD", value, p.math("MULTIPLY", p.math("SUBTRACT", p.noise(14 / size, 6), 0.5), 0.30)), *colors)
    i = np.arange((ny - 1) * nx).reshape(ny - 1, nx)[:, :-1].ravel()
    put(mesh(name, np.stack([gx, gy + y, lift + base], -1).reshape(-1, 3), np.stack([i, i + 1, i + nx + 1, i + nx], 1), p.done(p.solid(rock, 0.9, 0.05)), high=lift / lift.max()))


# 꼭대기의 높이는 수평선에서 그림 위 끝까지를 1로 본 비율
RIDGES = {
    "wide": (
        [(0.02, 0.33, 0.0), (0.12, 0.26, 0.02), (0.325, 0.27, 0.03), (0.43, 0.25, 0.0), (0.53, 0.35, 0.04), (0.605, 0.42, 0.02), (0.695, 0.60, 0.0), (0.765, 0.46, 0.05), (0.86, 0.53, 0.05), (0.97, 0.44, 0.0)],
        [(-0.03, 0.21, 0.0), (0.09, 0.15, 0.03), (0.22, 0.13, 0.0), (0.37, 0.17, 0.04), (0.50, 0.15, 0.0), (0.62, 0.20, 0.03), (0.76, 0.24, 0.0), (0.90, 0.20, 0.04), (1.02, 0.26, 0.0)],
    ),
    "tall": (
        [(0.05, 0.36, 0.0), (0.20, 0.29, 0.03), (0.40, 0.34, 0.0), (0.56, 0.44, 0.04), (0.69, 0.57, 0.0), (0.86, 0.45, 0.03), (0.98, 0.50, 0.0)],
        [(-0.03, 0.24, 0.0), (0.18, 0.19, 0.03), (0.38, 0.20, 0.0), (0.58, 0.24, 0.03), (0.80, 0.27, 0.0), (1.02, 0.29, 0.03)],
    ),
}
far_peaks, near_peaks = ([(x, LOOK["horizon"] * (1 - up), back) for x, up, back in line] for line in RIDGES[VIEW])
ridge("middle", 2600, -20, near_peaks, ((0.25, "#2F6F7C"), (0.55, "#5B9A8C"), (0.9, "#A9CF9C")), 0.36, 40)
ridge("peaks", 6000, -40, far_peaks, ((0.28, "#4A70B0"), (0.42, "#7C9CD0"), (0.50, "#D3E2F5"), (0.66, "#FFFFFF")), 0.70, 150)


# ── 나무
def tube(points, radii, k=6):
    points, a = np.asarray(points, float), np.linspace(0, 6.283, k, endpoint=False)
    co = np.concatenate([c + r * np.stack([np.cos(a), np.sin(a), np.zeros(k)], 1) for c, r in zip(points, radii)])
    return co, [(s * k + b, s * k + (b + 1) % k, (s + 1) * k + (b + 1) % k, (s + 1) * k + b) for s in range(len(points) - 1) for b in range(k)]


def join(parts):
    co, faces, n = [], [], 0
    for c, f in parts:
        co.append(np.asarray(c, float)); faces.append(np.asarray(f) + n); n += len(c)
    return np.concatenate(co), np.concatenate(faces)


BARK = Paint("bark")
BARK = BARK.done(BARK.solid("#8A6B52", 0.9, 0.05))


def leaves(name, colors, glow):
    p = Paint(name)
    who = p.node("ObjectInfo", out="Random")
    shade = p.math("ADD", p.attr("shade"), p.math("MULTIPLY", p.math("SUBTRACT", who, 0.5), 0.35), True)
    return p.done(p.leaf(p.ramp(shade, *colors), p.ramp(shade, *glow), 0.5))


def broad(seed, material, wide=0.36, tall=0.40, low=0.26, puffs=46, count=300, leaf=0.017):
    """가지 끝마다 잎이 뭉친 넓은잎나무. 높이는 1."""
    r = np.random.default_rng(seed)
    way = r.normal(size=(puffs, 3)); way[:, 2] = way[:, 2] * 0.9 + 0.25
    way /= np.linalg.norm(way, axis=1)[:, None]
    far = r.uniform(0.45, 1.0, puffs) ** 0.6
    middle = np.array([0, 0, low + tall * 0.95])
    at = middle + way * far[:, None] * [wide, wide, tall * 0.92]
    at[:, 2] = np.maximum(at[:, 2], low + 0.03)
    size = r.uniform(0.075, 0.125, puffs) * (wide / 0.36) ** 0.5
    n = puffs * count
    d = r.normal(size=(n, 3)); d /= np.linalg.norm(d, axis=1)[:, None]
    c = np.repeat(at, count, 0) + d * (np.repeat(size, count) * r.uniform(0.35, 1.08, n) ** 0.6)[:, None] * [1.15, 1.15, 0.72]
    a = r.normal(size=(n, 3)); a[:, 2] *= 0.5; a /= np.linalg.norm(a, axis=1)[:, None]
    b = np.cross(a, r.normal(size=(n, 3))); b /= np.linalg.norm(b, axis=1)[:, None]
    s = (leaf * r.uniform(0.6, 1.25, n))[:, None]
    co = np.stack([c - a * s, c - b * s * 0.62, c + a * s, c + b * s * 0.62], 1).reshape(-1, 3)
    shade = 0.12 + 0.75 * (c[:, 2] - low) / (1 - low) + 0.22 * d[:, 2] + r.normal(0, 0.09, n)
    crown = mesh(f"crown{seed}", co, np.arange(4 * n).reshape(-1, 4), material, False, shade=np.repeat(shade, 4))
    limbs = [tube([(0, 0, -0.04), (0.01, 0, low * 0.6), (0, 0.01, low + 0.1), (0, 0, low + tall)], [0.034, 0.025, 0.018, 0.006])]
    for k in range(0, puffs, 2):
        limbs.append(tube([(0, 0, low * r.uniform(0.7, 1.4)), (at[k] * [0.5, 0.5, 1] + [0, 0, low]) / 2 + [0, 0, 0.02], at[k]], [0.013, 0.008, 0.002], 4))
    co, faces = join(limbs)
    return crown, mesh(f"limbs{seed}", co, faces, BARK)


SUMMER = leaves("summer", ((0, "#1F7D54"), (0.45, "#3F9F58"), (1, "#8CC864")), ((0, "#47A552"), (1, "#C2DE6A")))
PINE = leaves("pine", ((0, "#2B6E5A"), (0.5, "#3F8765"), (1, "#7DB37A")), ((0, "#4E9A5E"), (1, "#A9D079")))
BLOSSOM = leaves("blossom", ((0, "#DFA0B4"), (0.5, "#F5C6D0"), (1, "#FFF0EE")), ((0, "#F2A9BE"), (1, "#FFE6E0")))
hero = [broad(60 + k, SUMMER, 0.40, 0.33, 0.30, 110, 620, 0.0085) for k in range(2)]
oaks = [broad(20 + k, SUMMER, 0.36 + 0.05 * k, 0.36) for k in range(4)]
slim = [broad(30 + k, PINE, 0.115, 0.46, 0.08, 40, 260, 0.014) for k in range(3)]
bushes = [broad(40 + k, SUMMER, 0.62, 0.42, 0.05, 26, 260, 0.032) for k in range(2)]
pale = [broad(50 + k, BLOSSOM, 0.42, 0.34) for k in range(2)]


def trees(kinds, spots):
    spots = np.array(spots, float)
    sow("tree", kinds, spots[:, 0], spots[:, 1], spots[:, 2], 0.02, 0.02)


def wood(count, x0, x1, y0, y1, size, keep=lambda x, y: True, near=None):
    x, y = rng.uniform(x0, x1, count), rng.uniform(y0, y1, count)
    if near is not None:
        ok = near(x / 60, y / 60) > rng.normal(0.55, 0.13, count)
        x, y = x[ok], y[ok]
    z = land(x, y)
    ok = (z > LAKE + 0.7) & keep(x, y)
    x, y = x[ok], y[ok]
    return np.stack([x, y, size * rng.uniform(0.7, 1.3, len(x))], 1)


groves = Waves(12, 6)
trees(oaks, [(SX + 17, SY + 6, 17), (SX + 27, SY + 14, 14), (SX - 19, SY + 9, 12), (SX + 38, SY + 2, 13), (SX - 27, SY + 16, 9)])
trees(slim, [(SX + 9.5, SY + 12, 15), (SX + 12.5, SY + 15, 12), (SX - 11, SY + 13, 13)])
trees(pale, [(SX - 9.5, SY - 5, 6.5), (SX + 14, SY - 8, 6)])
edge = LOOK["half"]
trees(hero, [(-edge * 1.00 * 58, 58, 13)])
trees(oaks, [(-edge * 0.84 * 66, 66, 10.5), (-edge * 0.72 * 90, 90, 9)])
trees(slim, [(-edge * 0.84 * 78, 78, 12), (-edge * 0.90 * 74, 74, 9)])
trees(oaks, wood(60, -230, -92, 120, 235, 14))
trees(slim, wood(26, -210, -84, 120, 225, 15))
trees(oaks, wood(24, SX + 30, SX + 130, 150, 260, 13))
trees(oaks, wood(3800, -520, 620, 420, 640, 12, near=groves))
trees(slim, wood(1300, -520, 620, 425, 640, 14, near=groves))
trees(oaks, wood(7000, -1100, 1200, 620, 1200, 14, near=groves))
trees(bushes, wood(70, -170, 160, 118, 220, 4.2, keep=lambda x, y: land(x, y) < LAKE + 6))


# ── 예배당
def chapel(at, turn, size):
    def shape(name, co, polys, material):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(map(float, c)) for c in co], [], polys)
        me.materials.append(material)
        me.update()
        put(me, at, size, turn)

    def plain(name, color, rough=0.8):
        p = Paint(name)
        return p.done(p.solid(color, rough, 0.1))

    wall, roof, glass, wood_ = plain("wall", "#FFF6E8"), plain("roof", "#B4654E"), Paint("glass"), plain("door", "#8B5E43")
    glass = glass.done(glass.node("Emission", {0: "#FFD98A", 1: 1.5}))
    box = lambda x0, x1, y0, y1, z0, z1: [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    sides = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7), (3, 2, 1, 0)]
    shape("hall", box(-1.5, 1.5, 0, 5.2, -0.6, 2.2) + [(0, 0, 4.0), (0, 5.2, 4.0)], [(0, 1, 5, 8, 4), (2, 3, 7, 9, 6), (0, 4, 7, 3), (1, 2, 6, 5)], wall)
    for s in (-1, 1):
        a = [(s * 1.78, -0.22, 1.84), (0, -0.22, 4.02), (0, 5.42, 4.02), (s * 1.78, 5.42, 1.84)]
        shape("roof", a + [(x, y, z + 0.16) for x, y, z in a], sides, roof)
    shape("tower", box(-0.72, 0.72, -1.1, 0.34, -0.6, 4.7), sides, wall)
    shape("eave", box(-0.84, 0.84, -1.22, 0.46, 4.62, 4.8), sides, wall)
    shape("spire", [(-0.86, -1.24, 4.78), (0.86, -1.24, 4.78), (0.86, 0.48, 4.78), (-0.86, 0.48, 4.78), (0, -0.38, 7.9)], [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], roof)
    gold = plain("gold", "#FFF3D0", 0.4)
    shape("cross", box(-0.045, 0.045, -0.42, -0.34, 7.8, 8.8), sides, gold)
    shape("cross", box(-0.27, 0.27, -0.42, -0.34, 8.36, 8.45), sides, gold)

    def arch(x, y, z, w, h, along):
        a = np.linspace(0, math.pi, 10)
        flat = [(-w, z), (w, z)] + [(w * math.cos(t), z + h + w * math.sin(t)) for t in a]
        return [(x + q, y, k) if along == "x" else (x, y + q, k) for q, k in flat]

    ring = [tuple(range(12))]
    shape("door", arch(0, -1.12, -0.1, 0.34, 1.1, "x"), ring, wood_)
    shape("bell", arch(0, -1.12, 3.3, 0.24, 0.55, "x"), ring, glass)
    for s in (-1, 1):
        shape("bell", arch(s * 0.735, -0.38, 3.3, 0.24, 0.55, "y"), ring, glass)
        for k in range(4):
            shape("window", arch(s * 1.515, 0.95 + 1.15 * k, 0.55, 0.2, 0.75, "y"), ring, glass)


chapel((SX, SY, float(land(SX, SY)) + 0.6), math.radians(-24), 1.9)


# ── 풀과 들꽃
def blades(seed, count, tall, spread, wide=0.0042, bend=0.45):
    r = np.random.default_rng(seed)
    q = np.linspace(0, 1, 6)
    parts, t = [], []
    for _ in range(count):
        a, length = r.uniform(0, 6.28), tall * r.uniform(0.5, 1.15)
        x0, y0 = r.normal(0, spread, 2)
        reach = length * r.uniform(0.1, bend)
        line = np.stack([x0 + math.cos(a) * reach * q**2, y0 + math.sin(a) * reach * q**2, length * (q - 0.12 * q**3)], 1)
        turn = a + r.uniform(0.6, 2.4)
        side = np.array([math.cos(turn), math.sin(turn), 0]) * wide * r.uniform(0.7, 1.4)
        w = (1 - q**1.7)[:, None] + 0.04
        parts.append((np.stack([line - side * w, line + side * w], 1).reshape(-1, 3), [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(5)]))
        t.append(np.repeat(q, 2))
    co, faces = join(parts)
    return co, faces, np.concatenate(t)


def green(name, low, high, glow0, glow1):
    p = Paint(name)
    who = p.math("MULTIPLY", p.math("SUBTRACT", p.node("ObjectInfo", out="Random"), 0.5), 0.5)
    t = p.math("ADD", p.attr("t"), who, True)
    return p.done(p.leaf(p.ramp(t, (0, low), (1, high)), p.ramp(t, (0, glow0), (1, glow1)), 0.55))


GRASS = green("grass", "#2A7A50", "#6DA65A", "#4A944E", "#AFCB70")
STEM = green("stem", "#3E8B4A", "#7DB854", "#5FAE45", "#C5DE62")
tufts = []
for k in range(6):
    co, faces, t = blades(60 + k, 70, 0.30 + 0.05 * k, 0.11)
    tufts.append(mesh(f"tuft{k}", co, faces, GRASS, False, t=t))


def petals(name, colors, glow):
    p = Paint(name)
    t = p.attr("t")
    # 꽃잎을 따라 흐르는 가는 결. 멀리 있는 꽃에는 across가 없어 결도 없다.
    vein = p.math("POWER", p.math("ABSOLUTE", p.math("SINE", p.math("MULTIPLY", p.attr("across"), 9.4))), 3)
    vein = p.math("MULTIPLY", p.math("MULTIPLY", vein, p.math("SUBTRACT", 1.15, t, True)), 0.30)
    front, back = p.ramp(t, *colors), p.ramp(t, *glow)
    return p.done(p.leaf(p.mix(vein, front, colors[0][1], "MULTIPLY"), p.mix(vein, back, colors[0][1], "MULTIPLY"), 0.5))


CENTER = Paint("center")
_dots = CENTER.node("TexVoronoi", {"Vector": CENTER.node("NewGeometry", out="Position"), "Scale": 520.0})
CENTER = CENTER.done(CENTER.solid(CENTER.ramp(_dots, (0.1, "#FFD24A"), (0.6, "#E8951C")), 0.8, 0.1, normal=CENTER.node("Bump", {"Strength": 0.9, "Distance": 0.002, "Height": _dots})))


def bloom(at, face, count, radius, wide, cup, r, tip=0.0):
    """꽃 한 송이. face는 꽃이 보는 쪽, cup은 오므린 정도."""
    face = np.asarray(face, float) / np.linalg.norm(face)
    a = np.cross(face, [0.3, 0.9, 0.2]); a /= np.linalg.norm(a)
    b = np.cross(face, a)
    parts, t = [], []
    q = np.array([0.0, 0.35, 0.72, 1.0])
    w = np.array([0.25, 0.85, 1.0, 0.35 + tip]) * wide
    for k in range(count):
        z = 6.283 * k / count + r.normal(0, 0.07)
        out, side = math.cos(z) * a + math.sin(z) * b, -math.sin(z) * a + math.cos(z) * b
        length, lift = radius * r.uniform(0.88, 1.08), cup * r.uniform(0.75, 1.3)
        line = at + out * (length * q)[:, None] + face * (length * lift * q**1.6)[:, None]
        parts.append((np.stack([line - side * w[:, None] * radius, line + side * w[:, None] * radius], 1).reshape(-1, 3), [(2 * j, 2 * j + 1, 2 * j + 3, 2 * j + 2) for j in range(3)]))
        t.append(np.repeat(q, 2))
    co, faces = join(parts)
    return co, faces, np.concatenate(t)


def knob(at, face, radius, high):
    face = np.asarray(face, float) / np.linalg.norm(face)
    a = np.cross(face, [0.3, 0.9, 0.2]); a /= np.linalg.norm(a)
    b, k = np.cross(face, a), 9
    rows = [(1.0, 0.0), (0.86, 0.55), (0.5, 0.9), (0.02, 1.0)]
    co = np.concatenate([at + face * radius * high * h + radius * s * np.stack([np.cos(z) * a + np.sin(z) * b for z in np.linspace(0, 6.283, k, endpoint=False)]) for s, h in rows])
    return co, [(s * k + j, s * k + (j + 1) % k, (s + 1) * k + (j + 1) % k, (s + 1) * k + j) for s in range(3) for j in range(k)]


def flower(seed, material, tall, heads, count, radius, wide, cup, eye, spread=0.09):
    r = np.random.default_rng(seed)
    stems, heads_, eyes, t, ts = [], [], [], [], []
    for _ in range(heads):
        a, x0, y0 = r.uniform(0, 6.28), *r.normal(0, spread, 2)
        length, reach = tall * r.uniform(0.7, 1.15), tall * r.uniform(0.05, 0.28)
        q = np.linspace(0, 1, 6)
        line = np.stack([x0 + math.cos(a) * reach * q**2, y0 + math.sin(a) * reach * q**2, length * q], 1)
        stems.append(tube(line, [0.0026, 0.0024, 0.0022, 0.002, 0.0018, 0.0018], 4)); ts.append(np.repeat(q, 4))
        face = np.array([math.cos(a) * 0.5 + r.normal(0, 0.3), math.sin(a) * 0.5 - 0.35 + r.normal(0, 0.3), 0.9])
        size = radius * r.uniform(0.8, 1.15)
        c, f, tt = bloom(line[-1], face, count, size, wide, cup, r, 0.3)
        heads_.append((c, f)); t.append(tt)
        eyes.append(knob(line[-1], face, size * eye, 0.6))
    co, f = join(stems)
    out = [mesh(f"stem{seed}", co, f, STEM, True, t=np.concatenate(ts))]
    co, f = join(heads_)
    out.append(mesh(f"head{seed}", co, f, material, False, t=np.concatenate(t)))
    co, f = join(eyes)
    out.append(mesh(f"eye{seed}", co, f, CENTER))
    return tuple(out)


WHITE = petals("white", ((0, "#F4F1DC"), (0.4, "#FFFFFF"), (1, "#FFFFFF")), ((0, "#F6EDB8"), (1, "#FFFDF2")))
GOLD = petals("gold", ((0, "#F2A413"), (0.5, "#FFC928"), (1, "#FFDD55")), ((0, "#FFB01F"), (1, "#FFE36B")))
ROSE = petals("rose", ((0, "#D6558C"), (0.4, "#F58FB4"), (1, "#FFC4D6")), ((0, "#F0699E"), (1, "#FFBBD0")))
SKYBLUE = petals("blue", ((0, "#4F63C4"), (0.5, "#7C97EE"), (1, "#B4C8FF")), ((0, "#6E7FE6"), (1, "#B8CBFF")))
daisy = [flower(70 + k, WHITE, 0.42 + 0.06 * k, 5, 15, 0.036, 0.15, 0.12, 0.30) for k in range(3)]
butter = [flower(80 + k, GOLD, 0.36 + 0.06 * k, 6, 5, 0.025, 0.52, 0.65, 0.25) for k in range(2)]
cosmos = [flower(90 + k, ROSE, 0.58 + 0.08 * k, 3, 8, 0.050, 0.34, 0.22, 0.17) for k in range(3)]
corn = [flower(100 + k, SKYBLUE, 0.50 + 0.06 * k, 4, 11, 0.031, 0.24, 0.45, 0.22) for k in range(2)]


def meadow(count, y0, y1, power=1.0):
    y = y0 + (y1 - y0) * rng.random(count) ** power
    x = rng.uniform(-1, 1, count) * (1.2 + y * LOOK["half"] * 1.12)
    ok = from_path(x, y) > path_width(y) * rng.uniform(1.0, 1.45, count)
    return x[ok], y[ok]


scale = 1.0 if W > 700 else 0.6
NEAR = 1.0 if VIEW == "wide" else 0.62  # 세로 그림은 발밑의 풀까지 보이므로 낮게 자란 풀을 쓴다.
for count, y0, y1, size in ((9000, 1.2, 6, NEAR), (16000, 6, 18, 1.35), (20000, 18, 60, 2.6), (16000, 60, 150, 5.5)):
    x, y = meadow(int(count * scale), y0, y1, 0.75)
    sow("grass", tufts, x, y, size * rng.uniform(0.7, 1.3, len(x)) * (0.85 + 0.15 * drift(x, y)), 0.16)


def patch(kinds, count, y0, y1, size, wave, level):
    """꽃은 저마다 좋아하는 자리에 모여 핀다."""
    x, y = meadow(count, y0, y1, 0.8)
    deep = 9 * np.log1p(y / 9)  # 멀어도 무리의 모양이 가로로 눌리지 않게 한다.
    ok = wave(9 * x / (4 + y), deep) + 0.45 * np.abs(x) / (1 + y * LOOK["half"]) > rng.normal(level, 0.30, len(x))
    x, y = x[ok], y[ok]
    sow("flower", kinds, x, y, size * rng.uniform(0.75, 1.3, len(x)), 0.14)


a, b, c, d = Waves(31, 5), Waves(32, 6), Waves(33, 5), Waves(34, 4)
for kinds, wave, level, near, middle, far_ in ((daisy, a, 0.40 if VIEW == "wide" else 0.75, 3000, 9000, 10000), (butter, b, 0.75, 1600, 5000, 6000), (cosmos, c, 0.95, 1000, 3600, 4200), (corn, d, 0.95, 1300, 3600, 3600)):
    patch(kinds, near, 1.3, 9, 1.0, wave, level)
    patch(kinds, middle, 9, 34, 1.35, wave, level)
    patch(kinds, far_, 34, 100, 2.6, wave, level + 0.2)

# 양쪽 구석에는 가까이서 핀 꽃을 그림 속 자리마다 하나씩 놓아 가운데를 액자처럼 두른다.
EYE = float(land(0, 0)) + LOOK["eye"]
PER = 2 * LOOK["half"]  # 1m 앞에서 그림 너비가 담는 길이


def spot(fx, fy, y):
    """그림 속 자리(fx, fy)에 보이는, y만큼 떨어진 점."""
    return np.array([(fx - 0.5) * PER * y, y, EYE + (LOOK["horizon"] - fy) * PER * H / W * y])


def stalk(head, r, thick=0.0021, lean=0.16):
    """땅에서 꽃까지 휘어 올라가는 줄기와 잎."""
    foot = head[:2] + [r.normal(-lean, lean * 0.7) * 0.6, r.normal(0.02, 0.05)]
    foot = np.array([*foot, float(land(*foot))])
    q = np.linspace(0, 1, 12)[:, None]
    middle = foot * 0.45 + head * 0.55 + [(foot[0] - head[0]) * 0.32, 0, 0.04]
    line = foot * (1 - q) ** 2 + 2 * middle * q * (1 - q) + head * q**2
    parts, t = [tube(line, thick * (1.25 - 0.4 * q[:, 0]), 6)], [np.repeat(q[:, 0], 6)]
    for at in r.uniform(0.35, 0.75, r.integers(1, 4)):
        k, a = int(at * 11), r.uniform(0, 6.28)
        size, s = r.uniform(0.05, 0.10), np.linspace(0, 1, 5)
        leaf = line[k] + np.stack([math.cos(a) * size * 0.6 * s, math.sin(a) * size * 0.6 * s, size * (s - 0.45 * s**2)], 1)
        side = np.array([-math.sin(a), math.cos(a), 0]) * 0.0035
        w = (np.sin(math.pi * (0.12 + 0.86 * s)))[:, None]
        parts.append((np.stack([leaf - side * w, leaf + side * w], 1).reshape(-1, 3), [(2 * j, 2 * j + 1, 2 * j + 3, 2 * j + 2) for j in range(4)]))
        t.append(np.repeat(0.4 + 0.6 * s, 2))
    put(mesh("stalk", *join(parts), STEM, True, t=np.concatenate(t)))


def corolla(material, at, face, size, r, count, wide, cup, shape, teeth=0.0, fold=0.35, layer=0.0, start=0.10):
    """가까이서 보는 꽃잎. shape는 밑동에서 끝까지의 너비, teeth는 끝이 갈라진 정도, fold는 가로로 오목한 정도."""
    face = np.asarray(face, float) / np.linalg.norm(face)
    a = np.cross(face, [0.3, 0.9, 0.2]); a /= np.linalg.norm(a)
    b = np.cross(face, a)
    rows, cols = 12, 9
    q, v = np.linspace(0, 1, rows)[:, None], np.linspace(-1, 1, cols)[None, :]
    width = np.interp(q, np.linspace(0, 1, len(shape)), shape) * wide * size
    # 끝을 둥글게 하고, teeth만큼 갈라지게 한다.
    reach = q - (q**5) * (0.16 * np.abs(v) ** 2.2 + teeth * (0.5 - 0.5 * np.cos(v * math.pi * 3)))
    parts, t, across = [], [], []
    for k in range(count):
        z = 6.283 * (k + layer) / count + r.normal(0, 0.05)
        out, side = math.cos(z) * a + math.sin(z) * b, -math.sin(z) * a + math.cos(z) * b
        length, lift, twist, wave = size * r.uniform(0.92, 1.06), cup * r.uniform(0.75, 1.25), r.normal(0, 0.16), r.uniform(0, 6.28)
        along = (start + (1 - start) * reach) * length
        up = length * lift * reach**1.7 + width * (fold * v**2 + twist * v * q) + length * 0.020 * np.sin(q * 6 + v * 2.2 + wave) * q
        co = at + out * along[..., None] + side * (width * v)[..., None] + face * up[..., None]
        i = np.arange((rows - 1) * cols).reshape(rows - 1, cols)[:, :-1].ravel()
        parts.append((co.reshape(-1, 3), np.stack([i, i + 1, i + cols + 1, i + cols], 1)))
        t.append(np.broadcast_to(q, (rows, cols)).ravel()); across.append(np.broadcast_to(v, (rows, cols)).ravel())
    put(mesh("petals", *join(parts), material, True, t=np.concatenate(t), across=np.concatenate(across)))


def head(kind, at, face, size, r):
    face = np.asarray(face, float) / np.linalg.norm(face)
    if kind == "daisy":
        corolla(WHITE, at, face, size * 1.04, r, 13, 0.120, r.uniform(0.02, 0.22), (0.55, 0.85, 1.0, 1.0, 0.86, 0.55), 0.03, 0.25)
        corolla(WHITE, at - face * size * 0.02, face, size, r, 13, 0.115, r.uniform(-0.02, 0.10), (0.55, 0.85, 1.0, 1.0, 0.86, 0.55), 0.03, 0.25, 0.5)
        put(mesh("eye", *knob(at, face, size * 0.29, 0.62), CENTER))
    elif kind == "rose":
        corolla(ROSE, at, face, size * 1.16, r, 8, 0.37, r.uniform(0.12, 0.42), (0.16, 0.42, 0.76, 0.98, 1.0, 0.80), 0.055, 0.18)
        put(mesh("eye", *knob(at, face, size * 0.18, 0.9), CENTER))
    elif kind == "blue":
        corolla(SKYBLUE, at, face, size * 1.04, r, 9, 0.27, 0.34, (0.14, 0.20, 0.34, 0.66, 1.0, 0.92), 0.20, 0.45)
        corolla(SKYBLUE, at, face, size * 0.64, r, 8, 0.20, 1.05, (0.2, 0.3, 0.5, 0.8, 1.0, 0.8), 0.24, 0.45, 0.5)
        put(mesh("eye", *knob(at, face, size * 0.15, 1.6), VIOLET))
    else:
        corolla(GOLD, at, face, size * 0.86, r, 5, 0.60, r.uniform(0.45, 0.85), (0.30, 0.62, 0.90, 1.0, 0.96, 0.72), 0.0, 0.42)
        put(mesh("eye", *knob(at, face, size * 0.17, 1.0), CENTER))


VIOLET = Paint("violet")
VIOLET = VIOLET.done(VIOLET.solid("#6A4FB8", 0.7, 0.1))
HAIR = Paint("hair")
HAIR = HAIR.done(HAIR.node("AddShader", {0: HAIR.leaf("#FBF8F0", "#FFFDF4", 0.55), 1: HAIR.node("Emission", {0: "#FFFFFF", 1: 0.09})}))
SEED = Paint("seed")
SEED = SEED.done(SEED.solid("#9A7348", 0.8, 0.1))


def parachute(at, up, size, r, hairs=30):
    """민들레 홀씨 하나. at은 갓털의 가운데."""
    up = np.asarray(up, float) / np.linalg.norm(up)
    a = np.cross(up, [0.31, 0.9, 0.21]); a /= np.linalg.norm(a)
    b = np.cross(up, a)
    parts = [tube([at - up * size * 1.25, at], [size * 0.012, size * 0.010], 4)]
    for k in range(hairs):
        z, high = 6.283 * k / hairs + r.normal(0, 0.09), r.uniform(0.18, 0.62)
        out = math.cos(z) * a + math.sin(z) * b
        q = np.linspace(0, 1, 4)[:, None]
        line = at + size * r.uniform(0.82, 1.0) * (out * q * (1 - 0.25 * high) + up * high * q**1.4)
        parts.append(tube(line, size * np.array([0.012, 0.011, 0.010, 0.006]), 3))
    co, faces = join(parts)
    put(mesh("hair", co, faces, HAIR))
    co, faces = tube(at - up * size * np.array([1.25, 1.36, 1.50, 1.62])[:, None], size * np.array([0.015, 0.045, 0.040, 0.008]), 6)
    put(mesh("seed", co, faces, SEED))


def clock(at, size, r, count=95, gone=0.0):
    """둥근 민들레. gone만큼은 오른쪽부터 바람에 날아갔다."""
    k = np.arange(count) + 0.5
    z, a = 1 - 2 * k / count, 2.39996 * k
    for d in np.stack([np.sqrt(1 - z * z) * np.cos(a), np.sqrt(1 - z * z) * np.sin(a), z], 1):
        if d[2] > -0.86 and d[0] + 0.5 * d[2] < 1.25 - 2.2 * gone + r.normal(0, 0.12):
            parachute(at + d * size * 0.62, d, size * 0.40, r, 15)
    put(mesh("core", *knob(at - [0, 0, size * 0.10], [0, 0, 1], size * 0.13, 1.4), SEED))


# 왼쪽과 오른쪽 꽃무리의 윗선: (가로 자리, 세로 자리). 이보다 위로 솟는 꽃은 따로 적는다.
FRAME = {
    "wide": dict(
        left=[(-0.02, 0.60), (0.08, 0.64), (0.18, 0.72), (0.27, 0.84), (0.34, 0.98)], right=[(0.66, 0.98), (0.74, 0.82), (0.82, 0.70), (0.90, 0.64), (1.02, 0.56)], count=(34, 40), gap=0.030, size=0.0165, reeds=560,
        special=[("rose", 0.794, 0.475), ("daisy", 0.836, 0.555), ("rose", 0.755, 0.635), ("butter", 0.965, 0.445), ("rose", 0.985, 0.535), ("daisy", 0.045, 0.535), ("rose", 0.105, 0.575), ("butter", 0.215, 0.665)],
        clock=[(0.262, 0.590, 0.036, 0.42), (0.175, 0.655, 0.030, 0.0)],
        fly=[(0.318, 0.545, 0.030, 30), (0.347, 0.440, 0.025, 42), (0.398, 0.170, 0.021, 34), (0.476, 0.098, 0.027, 48), (0.652, 0.078, 0.024, 40), (0.742, 0.140, 0.029, 52), (0.806, 0.052, 0.018, 33)],
    ),
    "tall": dict(
        left=[(-0.02, 0.70), (0.14, 0.74), (0.28, 0.82), (0.42, 0.93), (0.52, 1.02)], right=[(0.50, 1.02), (0.60, 0.91), (0.74, 0.80), (0.88, 0.72), (1.02, 0.66)], count=(34, 40), gap=0.047, size=0.027, reeds=230,
        special=[("rose", 0.820, 0.640), ("daisy", 0.895, 0.600), ("butter", 0.955, 0.665), ("daisy", 0.045, 0.610), ("rose", 0.180, 0.715)],
        clock=[(0.225, 0.622, 0.060, 0.42), (0.115, 0.672, 0.050, 0.0)],
        fly=[(0.330, 0.575, 0.048, 30), (0.400, 0.505, 0.036, 24), (0.470, 0.085, 0.038, 40), (0.640, 0.045, 0.030, 50), (0.800, 0.075, 0.044, 42), (0.900, 0.165, 0.030, 48)],
    ),
}[VIEW]
r = np.random.default_rng(17)
picked = [(k, x, y) for k, x, y in FRAME["special"]]
taken = [(x, y) for _, x, y in picked] + [(x, y) for x, y, *_ in FRAME["clock"]]
for (line, n) in ((FRAME["left"], FRAME["count"][0]), (FRAME["right"], FRAME["count"][1])):
    xs, tops = zip(*line)
    found = 0
    for _ in range(6000):
        fx = r.uniform(xs[0], xs[-1])
        low_ = np.interp(fx, xs, tops)
        fy = low_ + (1.04 - low_) * r.random() ** 1.25
        if min(math.hypot(fx - x, (fy - y) * H / W) for x, y in taken) > FRAME["gap"] * (0.8 + 0.5 * r.random()):
            taken.append((fx, fy)); found += 1
            # 글자가 놓이는 왼쪽 끝에는 밝은 꽃만 둔다.
            picked.append((r.choice(["daisy", "rose", "butter", "blue"], p=[0.45, 0.20, 0.27, 0.08] if fx < 0.2 else [0.38, 0.22, 0.20, 0.20]), fx, fy))
        if found == n:
            break
for kind, fx, fy in picked:
    y = r.uniform(1.25, 2.5)
    at = spot(fx, fy, y)
    at[2] = max(at[2], float(land(at[0], at[1])) + 0.10)
    size = FRAME["size"] * PER * y * r.uniform(0.80, 1.20) * {"daisy": 1.0, "rose": 1.12, "blue": 0.92, "butter": 0.92}[kind]
    face = np.array([r.normal(-0.15, 0.40), r.normal(-0.55, 0.30), r.uniform(0.45, 1.0)])
    stalk(at, r)
    head(kind, at, face, size, r)
for fx, fy, size, gone in FRAME["clock"]:
    at = spot(fx, fy, 1.6)
    stalk(at - [0, 0, size * PER * 0.16], r, 0.0026, 0.05)
    clock(at, size * PER * 1.6, r, gone=gone)
for fx, fy, size, tilt in FRAME["fly"]:
    tilt += r.normal(0, 8)
    parachute(spot(fx, fy, y := r.uniform(1.3, 2.4)), [math.sin(math.radians(tilt)), r.normal(-0.15, 0.2), math.cos(math.radians(tilt))], size * PER * y * 0.72, r, 52)

reeds = []
for k in range(3):
    co, faces, t = blades(120 + k, 20, 0.62, 0.08, 0.0028, 0.5)
    reeds.append(mesh(f"reed{k}", co, faces, GRASS, False, t=t))
n = FRAME["reeds"]
y = rng.uniform(1.35, 3.4, n)
side = rng.uniform(0.42, 1.12, n)
sow("frame", reeds, np.where(rng.random(n) < 0.46, -1, 1) * y * LOOK["half"] * side, y, (0.25 + 0.75 * side) * rng.uniform(0.7, 1.15, n), 0.13)

# ── 빛과 카메라
sun = bpy.data.lights.new("sun", "SUN")
sun.energy, sun.angle, sun.color = 9.6, 0.03, rgb("#FFE0AE")[:3]
lamp = bpy.data.objects.new("sun", sun)
scene.collection.objects.link(lamp)
# 해를 등진 산의 골짜기와 눈이 드러나도록 산에만 옆에서 빛을 더한다.
side = bpy.data.lights.new("side", "SUN")
side.energy, side.angle, side.color = 5.2, 0.05, rgb("#FFE9CC")[:3]
glow = bpy.data.objects.new("side", side)
scene.collection.objects.link(glow)
glow.rotation_euler = Vector((0.86, 0.42, -0.50)).to_track_quat("-Z", "Y").to_euler()
hills = bpy.data.collections.new("hills")
for each in scene.objects:
    if each.name.startswith(("peaks", "middle")):
        hills.objects.link(each)
glow.light_linking.receiver_collection = hills
# 해를 등진 비탈과 수풀이 납작해 보이지 않도록 옆에서 부드러운 빛을 조금 더한다.
fill = bpy.data.lights.new("fill", "SUN")
fill.energy, fill.angle, fill.color = 2.3, 0.35, rgb("#FFF3D6")[:3]
soft = bpy.data.objects.new("fill", fill)
scene.collection.objects.link(soft)
soft.rotation_euler = Vector((0.92, 0.30, -0.62)).to_track_quat("-Z", "Y").to_euler()
soft.visible_glossy = False
lamp.visible_glossy = False  # 물에는 하늘 그림의 해가 비친다.
lamp.rotation_euler = (-SUN).to_track_quat("-Z", "Y").to_euler()
world = bpy.data.worlds.new("sky")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = rgb("#ECF0E6")
world.node_tree.nodes["Background"].inputs[1].default_value = 0.80

lens = bpy.data.cameras.new("eye")
eye = bpy.data.objects.new("eye", lens)
scene.collection.objects.link(eye)
scene.camera = eye
eye.location = (0, 0, float(land(0, 0)) + LOOK["eye"])
eye.rotation_euler = (math.radians(90), 0, 0)
lens.sensor_fit, lens.sensor_width, lens.lens = "HORIZONTAL", 36, 18 / LOOK["half"]
lens.shift_y = -(0.5 - LOOK["horizon"]) * H / W
lens.clip_start, lens.clip_end = 0.05, 30000
lens.dof.use_dof, lens.dof.focus_distance, lens.dof.aperture_fstop = True, LOOK["focus"], lens.lens / 1000 / LOOK["lens"]

# 하늘 그림. 물에도 비친다.
far = 20000
half = far * LOOK["half"]
top, bottom = LOOK["horizon"] * 2 * half * H / W, (LOOK["horizon"] - 1) * 2 * half * H / W
half, top, bottom = half * 2, top * 1.5 - bottom * 0.5, bottom * 1.5 - top * 0.5  # 그림보다 두 배 넓게 놓는다.
p = Paint("sky")
picture = p.nodes.new("ShaderNodeTexImage")
picture.image, picture.extension = bpy.data.images.load(SKY), "EXTEND"
# 물에 비칠 때만 해가 눈부시게 밝다.
bright = p.math("POWER", p.node("RGBToBW", {0: picture.outputs[0]}), 14)
bright = p.math("ADD", 1.0, p.math("MULTIPLY", p.math("MULTIPLY", bright, 7), p.math("SUBTRACT", 1.0, p.node("LightPath", out="Is Camera Ray"))))
p.links.new(p.node("Emission", {0: picture.outputs[0], 1: bright}), p.nodes.new("ShaderNodeOutputMaterial").inputs[0])
z = eye.location.z
me = mesh("sky", [(-half, far, z + bottom), (half, far, z + bottom), (half, far, z + top), (-half, far, z + top)], [(0, 1, 2, 3)], p.mat)
me.uv_layers.new().data.foreach_set("uv", [-0.5, -0.5, 1.5, -0.5, 1.5, 1.5, -0.5, 1.5])
sheet = put(me)
sheet.visible_diffuse = sheet.visible_shadow = sheet.visible_transmission = False

r = scene.render
r.engine, r.resolution_x, r.resolution_y, r.film_transparent = "CYCLES", W, H, True
scene.cycles.samples, scene.cycles.use_denoising, scene.cycles.max_bounces = SPP, True, 5
scene.cycles.transparent_max_bounces = 4
# 밝기를 줄이지 않고 그대로 넘긴다. 색은 paint_valley.py에서 정한다.
r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.color_depth = "OPEN_EXR", "RGBA", "16"


def shoot():
    r.filepath = OUT + ".exr"
    bpy.ops.render.render(write_still=True)
    shot = bpy.data.images.load(r.filepath)
    dots = np.empty(W * H * 4, np.float32)
    shot.pixels.foreach_get(dots)
    bpy.data.images.remove(shot)
    return dots.reshape(H, W, 4)[::-1]


full = shoot()
# 렌즈의 흐림 때문에 하늘도 살짝 흐려진다. 하늘만 또렷하게 되살릴 수 있도록 땅이 하늘을 가린 정도를 네 번째 칸에 담는다.
sheet.visible_camera = False
scene.cycles.samples, scene.cycles.use_denoising, scene.cycles.max_bounces = max(12, SPP // 4), False, 0
cover = shoot()[..., 3:]
# 다섯째 칸은 호수를 뺀 땅이다. 대표 색은 풀과 나무에만 물들고 물에는 물들지 않는다.
bpy.data.objects["lake"].is_holdout = True
np.save(OUT, np.concatenate([full[..., :3], cover, shoot()[..., 3:]], 2).astype(np.float16))
