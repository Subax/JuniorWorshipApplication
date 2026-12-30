"""철마다 고르는 배경 여섯 장의 땅과 나무. python season.py 이름 너비 높이 표본수 나올파일"""
import sys, math
import numpy as np
import bpy
from mathutils import Vector

NAME, W, H, SPP, OUT = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
def srgb(h):
    c = [int(h[i:i+2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c) + (1,)

LOOK = {
    "spring": dict(seed=14, near=("#2FA866", "#6CCB58", "#A9E060", "#DDF38A"), away=("#8FD3B5", "#B5E3B0", "#EAF2B4"), fog=("#FFF3DC", "#FFEFEA", "#FFE3EC", "#F6DDF0"), rows=.25,
                   sun=(4.6, "#FFE3C0"), sky=("#FFE6EC", .75), dirs=(.72, -.45, -.5)),
    "fall": dict(seed=8, near=("#93984A", "#CDB24C", "#EFC95A", "#FFE58C"), away=("#C9B678", "#EBCD88", "#FFEBB4"), fog=("#FFF1CC", "#FFEBC4", "#FFE0BE", "#F9D3BE"), rows=.3,
                 sun=(4.8, "#FFD49A"), sky=("#FFE9CF", .62), dirs=(.78, -.5, -.38)),
    "snow": dict(seed=5, near=("#CFE3F2", "#E8F2FA", "#FAFDFF", "#FFFFFF"), away=("#C9DDF0", "#E2EEF8", "#FFFFFF"), fog=("#FFF4E4", "#F7F3F0", "#E9F0F8", "#D8E8F6"), rows=0,
                 sun=(3.3, "#FFE6C8"), sky=("#CFE4FA", .72), dirs=(.8, -.5, -.36)),
    "xmas": dict(seed=2, near=("#A9BFE0", "#C6D6EE", "#E6EEFA", "#FFFFFF"), away=("#A6B9DE", "#C3D0EC", "#E9EEFC"), fog=("#9FB2DE", "#A9B8E2", "#C2C4EA", "#D8CBEA"), rows=0,
                 sun=(1.5, "#CFDCFF"), sky=("#8EA4DC", .62), dirs=(-.55, -.5, -.6)),
    "camp": dict(seed=4, near=("#4D7F86", "#639A92", "#86B79C", "#B6D3A6"), away=("#7C8FC0", "#98A6D2", "#C3BEE2"), fog=("#A79AD6", "#B9A2D8", "#E0AFCB", "#F2BFBE"), rows=0,
                 sun=(1.3, "#FFC9B0"), sky=("#8F92D6", .72), dirs=(-.7, -.5, -.4)),
}[NAME]

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
rng = np.random.default_rng(LOOK["seed"])

def mesh(name, co, faces, mats=(), smooth=True, **values):
    me = bpy.data.meshes.new(name); co = np.asarray(co, np.float32); faces = np.asarray(faces, np.int32); k = faces.shape[1]
    me.vertices.add(len(co)); me.vertices.foreach_set("co", co.ravel()); me.loops.add(faces.size); me.loops.foreach_set("vertex_index", faces.ravel())
    me.polygons.add(len(faces)); me.polygons.foreach_set("loop_start", np.arange(0, faces.size, k, dtype=np.int32)); me.update(calc_edges=True)
    if smooth: me.shade_smooth()
    for key, val in values.items():
        me.attributes.new(key, "FLOAT", "POINT").data.foreach_set("value", np.asarray(val, np.float32).ravel())
    for m in mats: me.materials.append(m)
    return me
def put(me, at=(0, 0, 0), size=1, turn=0, lean=0):
    ob = bpy.data.objects.new(me.name, me); sc.collection.objects.link(ob); ob.location = at; ob.scale = (size,) * 3; ob.rotation_euler = (lean, 0, turn); return ob
class Mat:
    def __init__(self, name):
        self.m = bpy.data.materials.new(name); self.m.use_nodes = True; self.N, self.L = self.m.node_tree.nodes, self.m.node_tree.links; self.N.clear()
    def node(self, t, **kw):
        n = self.N.new(t)
        for k, v in kw.items(): setattr(n, k, v)
        return n
    def math(self, op, a, b=None, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        for s, v in zip(n.inputs, (a, b)):
            if v is None: continue
            if isinstance(v, (int, float)): s.default_value = v
            else: self.L.new(v, s)
        return n.outputs[0]
    def attr(self, name): return self.node("ShaderNodeAttribute", attribute_name=name).outputs["Fac"]
    def ramp(self, fac, *stops):
        n = self.node("ShaderNodeValToRGB"); n.color_ramp.interpolation = "EASE"; e = n.color_ramp.elements
        while len(e) < len(stops): e.new(.5)
        for el, (p, c) in zip(e, stops): el.position, el.color = p, srgb(c)
        self.L.new(fac, n.inputs[0]); return n.outputs[0]
    def blend(self, fac, a, b, kind="MIX"):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=kind)
        for s, v in ((n.inputs[0], fac), (n.inputs[6], a), (n.inputs[7], b)):
            if isinstance(v, (int, float)): s.default_value = v
            elif isinstance(v, str): s.default_value = srgb(v)
            else: self.L.new(v, s)
        return n.outputs[2]
    def bsdf(self, color, rough=.7, sheen=.4, spec=.2, normal=None, emit=None, power=0):
        n = self.node("ShaderNodeBsdfPrincipled"); i = n.inputs
        for s, v in ((i["Base Color"], color), (i["Normal"], normal), (i["Emission Color"], emit)):
            if isinstance(v, str): s.default_value = srgb(v)
            elif v is not None: self.L.new(v, s)
        i["Roughness"].default_value = rough; i["Sheen Weight"].default_value = sheen; i["Specular IOR Level"].default_value = spec; i["Emission Strength"].default_value = power
        return n.outputs[0]
    def out(self, shader, foggy=True, valley=None):
        """멀수록 안개에 잠긴다. valley가 있으면 골짜기에 안개가 고인다."""
        if foggy:
            far = self.math("DIVIDE", self.node("ShaderNodeCameraData").outputs["View Z Depth"], 215, True)
            f = self.math("MULTIPLY", self.math("POWER", far, .72), .98)
            if valley is not None: f = self.math("ADD", f, self.math("MULTIPLY", self.math("MULTIPLY", self.math("SUBTRACT", .5, self.math("MULTIPLY", valley, .5), True), self.math("POWER", far, .45)), .5), True)
            sx = self.node("ShaderNodeSeparateXYZ"); self.L.new(self.node("ShaderNodeTexCoord").outputs["Window"], sx.inputs[0])
            e = self.node("ShaderNodeEmission"); self.L.new(self.ramp(sx.outputs[0], *zip((0, .3, .65, 1), LOOK["fog"])), e.inputs[0])
            m = self.node("ShaderNodeMixShader"); self.L.new(f, m.inputs[0]); self.L.new(shader, m.inputs[1]); self.L.new(e.outputs[0], m.inputs[2]); shader = m.outputs[0]
        self.L.new(shader, self.node("ShaderNodeOutputMaterial").inputs[0]); return self.m

# ── 땅 (기본 배경의 언덕과 같은 식)
def swell(x, y, scale, n, stretch=1.0, turn=.5):
    out = np.zeros_like(x)
    for _ in range(n):
        a = rng.normal(0, turn); k = 2 * math.pi / (scale * rng.uniform(.7, 1.45)); p = rng.uniform(0, 6.28)
        out += np.sin(k * (x * math.sin(a) / stretch + y * math.cos(a)) + p) * rng.uniform(.6, 1)
    return out / math.sqrt(n)
NX, NY = (900, 1200) if W > 900 else (600, 800)
u = np.linspace(-1, 1, NX); v = np.linspace(0, 1, NY); ys = 6 + 210 * v ** 1.9
X = u[None, :] * (9 + ys[:, None] * .75); Y = np.repeat(ys[:, None], NX, 1)
wx = X + 5 * swell(X, Y, 60, 4, 1, 1.2); wy = Y + 5 * swell(X, Y, 55, 4, 1, 1.2)
big = swell(wx, wy, 34, 6, 2.6, .55); small = swell(wx, wy, 15, 5, 2.2, .7)
amp = np.clip((Y + 6) / 30, .4, 1) * (1 + Y / 120)
Z = amp * (2.5 * big + .55 * small); Z = Z + .9 * np.logaddexp(0, Z / .9) * .35 + Y * .012
rows = wx * .55 + 4.84 * big + .22 * wy + 1.5 * swell(X, Y, 40, 3, 1, 1.5)
i = np.arange((NY - 1) * NX).reshape(NY - 1, NX)[:, :-1].ravel()
def ground(x, y):
    fy = np.interp(y, ys, np.arange(NY)); r = int(round(fy)); return float(np.interp(x / (9 + y * .75), u, Z[r]))
m = Mat("land"); lift = m.attr("lift"); hgt = m.math("ADD", m.math("MULTIPLY", lift, .28), .5, True)
far = m.math("DIVIDE", m.node("ShaderNodeCameraData").outputs["View Z Depth"], 215, True)
nearby = m.math("SUBTRACT", 1, m.math("MULTIPLY", far, 2.6), True)
base = m.blend(m.math("POWER", far, .7), m.ramp(hgt, *zip((0, .45, .8, 1), LOOK["near"])), m.ramp(hgt, *zip((0, .5, 1), LOOK["away"])))
pos = m.node("ShaderNodeNewGeometry").outputs["Position"]
def noise(scale, detail):
    n = m.node("ShaderNodeTexNoise"); m.L.new(pos, n.inputs["Vector"]); n.inputs["Scale"].default_value = scale; n.inputs["Detail"].default_value = detail; return n.outputs[0]
wave = m.math("ADD", m.math("MULTIPLY", m.math("SINE", m.math("ADD", m.math("MULTIPLY", m.attr("rows"), 15), m.math("MULTIPLY", noise(.9, 3), 1.6))), .5), .5)
if LOOK["rows"]: base = m.blend(m.math("MULTIPLY", m.math("MULTIPLY", m.math("SUBTRACT", 1, wave), .6 * LOOK["rows"]), nearby), base, "#D8CF9A" if NAME == "fall" else "#B5DDB0", "MULTIPLY")
b = m.node("ShaderNodeBump"); b.inputs["Strength"].default_value = .5; b.inputs["Distance"].default_value = .07
m.L.new(m.math("MULTIPLY", m.math("ADD", m.math("MULTIPLY", wave, LOOK["rows"]), m.math("MULTIPLY", noise(9 if LOOK["rows"] else 5, 4), .35)), nearby), b.inputs["Height"])
put(mesh("land", np.stack([X, Y, Z], -1).reshape(-1, 3), np.stack([i, i + 1, i + NX + 1, i + NX], 1), [m.out(m.bsdf(base, .62, .5, .25, b.outputs[0]), valley=lift)], lift=Z / amp / 2.5, rows=rows))

# ── 나무
def ball(n=10):
    t = np.linspace(0, math.pi, n); p = np.linspace(0, 2 * math.pi, 2 * n, endpoint=False); T, P = np.meshgrid(t, p, indexing="ij")
    co = np.stack([np.sin(T) * np.cos(P), np.sin(T) * np.sin(P), np.cos(T)], -1).reshape(-1, 3); k = 2 * n
    f = [(a * k + b, (a + 1) * k + b, (a + 1) * k + (b + 1) % k, a * k + (b + 1) % k) for a in range(n - 1) for b in range(k)]
    return co, np.array(f)
def tube(points, radii, k=8):
    points = np.asarray(points, float); a = np.linspace(0, 2 * math.pi, k, endpoint=False)
    co = np.concatenate([p + r * np.stack([np.cos(a), np.sin(a), np.zeros(k)], 1) for p, r in zip(points, radii)])
    return co, np.array([(s * k + b, s * k + (b + 1) % k, (s + 1) * k + (b + 1) % k, (s + 1) * k + b) for s in range(len(points) - 1) for b in range(k)])
def leafy(name, deep, mid, tip, bark, seed):
    """둥근 덩이 위에 잎(꽃잎)을 빼곡히 얹은 나무. 높이는 약 1."""
    r = np.random.default_rng(seed); parts, fs, ks, n = [], [], [], 0
    blobs = [(np.array([0, 0, .68]), .24)] + [(np.array([math.cos(a) * d, math.sin(a) * d * .9, h]), s) for a, d, h, s in
             [(r.uniform(0, 6.28), r.uniform(.12, .29), r.uniform(.50, .86), r.uniform(.12, .19)) for _ in range(15)]]
    sco, sf = ball()
    for c, s in blobs:
        parts.append(c + sco * s * .86 * [1, 1, .85]); fs.append(sf + n); n += len(sco); ks.append(np.full(len(sco), -.25))
    for c, s in blobs:
        q = int(5200 * s ** 1.6); d = r.normal(size=(q, 3)); d /= np.linalg.norm(d, axis=1)[:, None]
        at = c + d * s * r.uniform(.84, 1.10, (q, 1)) * [1, 1, .85]; ax = np.cross(d + r.normal(0, .55, (q, 3)), r.normal(size=(q, 3))); ax /= np.linalg.norm(ax, axis=1)[:, None]
        bx = np.cross(d + r.normal(0, .5, (q, 3)), ax); bx /= np.linalg.norm(bx, axis=1)[:, None]; sz = r.uniform(.011, .022, (q, 1))
        parts.append(np.stack([at - ax * sz, at - bx * sz * .7, at + ax * sz, at + bx * sz * .7], 1).reshape(-1, 3)); fs.append(np.arange(q * 4).reshape(-1, 4) + n); n += q * 4; ks.append(np.repeat(r.normal(0, .16, q), 4))
    co = np.concatenate(parts); shade = np.concatenate(ks) + (co[:, 2] - .42) / .55
    m = Mat(name); col = m.ramp(m.attr("shade"), (0, deep), (.5, mid), (1, tip)); body = m.bsdf(col, .7, .3, .15)
    tr = m.node("ShaderNodeBsdfTranslucent"); m.L.new(col, tr.inputs[0]); mix = m.node("ShaderNodeMixShader"); mix.inputs[0].default_value = .4; m.L.new(body, mix.inputs[1]); m.L.new(tr.outputs[0], mix.inputs[2])
    crown = mesh(name, co, np.concatenate(fs), [m.out(mix.outputs[0])], smooth=False, shade=shade)
    bm = Mat(name + "bark"); bk = bm.out(bm.bsdf(bark, .8, 0, .1)); limbs = [([(0, 0, -.05), (.012, .01, .2), (-.01, .02, .42), (0, 0, .62)], [.036, .026, .02, .010])]
    for k in range(5):
        a = k * 1.256 + r.uniform(-.3, .3); limbs.append(([(0, .01, .30 + .03 * k), (math.cos(a) * .10, math.sin(a) * .10, .46 + .03 * k), (math.cos(a) * .22, math.sin(a) * .2, .62 + .03 * k)], [.016, .011, .005]))
    pc, pf, n = [], [], 0
    for pts, rad in limbs: c, f = tube(pts, rad); pc.append(c); pf.append(f + n); n += len(c)
    return crown, mesh(name + "limbs", np.concatenate(pc), np.concatenate(pf), [bk])
def fir(name, deep, light, snow, seed, glow=False):
    """층층이 내려오는 전나무. snow는 윗면에 쌓인 눈의 양."""
    r = np.random.default_rng(seed); parts, fs, n, tiers, k = [], [], 0, 11, 44
    for t in range(tiers):
        f = t / (tiers - 1); top = 1.0 - f * .74; drop = .15 + .05 * f; rad = .035 + .25 * f ** .85; a = np.linspace(0, 2 * math.pi, k, endpoint=False) + r.uniform(0, 1)
        jag = 1 + .20 * np.where(np.arange(k) % 2, 1, -1) * r.uniform(.5, 1.2, k) + r.normal(0, .05, k)
        for s in range(4):
            q = s / 3; rr = rad * q ** .9 * (1 + (jag - 1) * q); parts.append(np.stack([np.cos(a) * rr, np.sin(a) * rr, np.full(k, top - drop * q ** 1.25) - .02 * q * (jag - 1) * 4], 1))
        fs += [(n + s * k + b, n + (s + 1) * k + b, n + (s + 1) * k + (b + 1) % k, n + s * k + (b + 1) % k) for s in range(3) for b in range(k)]; n += 4 * k
    m = Mat(name); g = m.node("ShaderNodeNewGeometry"); z = m.node("ShaderNodeSeparateXYZ"); m.L.new(g.outputs["Normal"], z.inputs[0])
    nz = m.node("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 14; m.L.new(m.node("ShaderNodeTexCoord").outputs["Object"], nz.inputs["Vector"])
    f = m.math("MULTIPLY", m.math("SUBTRACT", m.math("ADD", z.outputs[2], m.math("MULTIPLY", nz.outputs[0], .7)), 1.15 - snow, True), 4, True)
    me = mesh(name, np.concatenate(parts), np.array(fs), [m.out(m.bsdf(m.blend(f, m.ramp(m.math("ADD", z.outputs[2], .1), (0, deep), (1, light)), "#F6FAFF"), .8, .3, .15))])
    c, tf = tube([(0, 0, -.06), (0, 0, .3)], [.03, .024]); bm = Mat(name + "bark"); return me, mesh(name + "trunk", c, tf, [bm.out(bm.bsdf("#6B4A3A", .9, 0, .1))])
def plant(kinds, spots):
    for x, y, size in spots:
        for me in kinds[rng.integers(len(kinds))]: put(me, (x, y, ground(x, y) - .04 * size), size, rng.uniform(0, 6.28))
def crowd(n, x0, x1, y0, y1, size, spread=.25):
    """한쪽에 모여 자란 숲."""
    out = [(rng.normal((x0 + x1) / 2, (x1 - x0) / 3.2), rng.uniform(y0, y1), size * rng.uniform(1 - spread, 1 + spread)) for _ in range(n)]; return [s for s in out if abs(s[0]) < 6 + s[1] * .7]

def tuft(name, blades, tall, color, seed, head=None, flower=None):
    """앞쪽 언덕에 돋은 풀 한 포기. head는 이삭, flower는 꽃의 색."""
    r = np.random.default_rng(seed); co, f, t = [], [], []; n = 0
    def add(c, q, v):
        nonlocal n
        co.append(np.asarray(c)); f.append(np.asarray(q) + n); t.append(np.full(len(c), v) if np.isscalar(v) else v); n += len(c)
    for b in range(blades):
        a, l, w = r.uniform(0, 6.28), tall * r.uniform(.55, 1.15), .010 * r.uniform(.8, 1.4); bend = r.uniform(.1, .5) * l; x0, y0 = r.normal(0, .16, 2); q = np.linspace(0, 1, 6)
        c = np.stack([x0 + math.cos(a) * bend * q ** 2, y0 + math.sin(a) * bend * q ** 2, l * q], 1); side = np.array([-math.sin(a), math.cos(a), 0]) * w; ww = (1 - q ** 2)[:, None] + .08
        add(np.stack([c - side * ww, c + side * ww], 1).reshape(-1, 3), [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(5)], np.repeat(q, 2))
        if head and b % 2 == 0:
            for k in range(9):
                p = c[-1] + (c[-1] - c[-2]) * (k * .16 - .3); d = .016 + .010 * math.sin(math.pi * (k + 1) / 10); v = np.array([math.cos(a + k * 2.4), math.sin(a + k * 2.4), 0]) * d; up = np.array([0, 0, .034]); add([p - up * .4, p + v, p + up, p - v], [(0, 1, 2, 3)], 1.3)
        if flower and b % 7 == 0:
            p = c[-1]; k = 6
            for j in range(k): z = j * 6.283 / k; z2 = z + .5; add([p, p + np.array([math.cos(z - .4), math.sin(z - .4), .25]) * .05, p + np.array([math.cos(z), math.sin(z), .2]) * .085, p + np.array([math.cos(z + .4), math.sin(z + .4), .25]) * .05], [(0, 1, 2, 3)], 2.)
    m = Mat(name); v = m.attr("t"); c = m.ramp(v, *color); 
    if head: c = m.blend(m.math("GREATER_THAN", v, 1.1), c, head)
    if flower: c = m.blend(m.math("GREATER_THAN", v, 1.6), c, flower)
    d = m.bsdf(c, .7, .3, .1); tr = m.node("ShaderNodeBsdfTranslucent"); m.L.new(c, tr.inputs[0]); mx = m.node("ShaderNodeMixShader"); mx.inputs[0].default_value = .5; m.L.new(d, mx.inputs[1]); m.L.new(tr.outputs[0], mx.inputs[2])
    return mesh(name, np.concatenate(co), np.concatenate(f), [m.out(mx.outputs[0])], smooth=False, t=np.concatenate(t))
def sow(kinds, count, y0, y1, size):
    for _ in range(count):
        y = y0 + (y1 - y0) * rng.random() ** .8; x = rng.uniform(-1, 1) * (3 + y * .62); put(kinds[rng.integers(len(kinds))], (x, y, ground(x, y) - .02), size * rng.uniform(.75, 1.25), rng.uniform(0, 6.28))

def glow(name, color, power):
    m = Mat(name); e = m.node("ShaderNodeEmission"); e.inputs[0].default_value = srgb(color); e.inputs[1].default_value = power; return m.out(e.outputs[0], foggy=False)
def lamp(at, color, energy, size=.3):
    l = bpy.data.lights.new("lamp", "POINT"); l.energy = energy; l.color = srgb(color)[:3]; l.shadow_soft_size = size; o = bpy.data.objects.new("lamp", l); sc.collection.objects.link(o); o.location = at

if NAME == "spring":
    kinds = [leafy(f"cherry{k}", d, mm, t, "#7A5548", k) for k, (d, mm, t) in enumerate([("#E88BA8", "#F9BCCD", "#FFE6EC"), ("#F0A0B8", "#FFCFDB", "#FFF3F5"), ("#E57F9F", "#F6AEC4", "#FFDDE6")])]
    plant(kinds, [(10.6, 23, 7.4), (15.5, 27, 6.0), (-13.8, 27, 6.4), (-19, 33, 6.2), (18.5, 38, 6.0), (24, 42, 5.6), (-9.5, 41, 4.6)] + crowd(26, 6, 46, 58, 95, 5.4) + crowd(22, -62, -14, 62, 100, 5.2) + crowd(20, -30, 50, 110, 150, 5))
if NAME == "spring":
    green = ((0, "#5DB65A"), (1, "#CDEB7C")); sow([tuft(f"grass{k}", 26, .42, green, 40 + k, flower=c) for k, c in enumerate((None, None, None, "#FFFFFF", "#FFE27A", "#FFC4D6"))], 4200, 6.2, 30, 1.1)
if NAME == "fall":
    gold = ((0, "#B79A3F"), (1, "#FFDC7A")); sow([tuft(f"rice{k}", 22, .85, gold, 40 + k, head="#FFE08A") for k in range(5)], 5200, 6.2, 34, 1.05)
if NAME == "fall":
    kinds = [leafy(f"maple{k}", d, mm, t, "#6E4A36", 10 + k) for k, (d, mm, t) in enumerate([("#C4431F", "#EE7A35", "#FFB866"), ("#D9861B", "#F6B63C", "#FFE48E"), ("#B93A2A", "#E4623C", "#FFA36B")])]
    plant(kinds, [(11.2, 24, 7.6), (16, 28, 6.4), (-14, 28, 6.2), (-19.5, 34, 6.4), (20, 40, 6), (25, 44, 5.4)] + crowd(28, 6, 50, 60, 98, 5.6) + crowd(24, -66, -14, 64, 104, 5.4) + crowd(18, -30, 50, 112, 150, 5))
if NAME in ("snow", "xmas"):
    tone = ("#1F6B5C", "#5FA98F") if NAME == "snow" else ("#1F4F66", "#4F8C93")
    kinds = [fir(f"fir{k}", *tone, s, 20 + k) for k, s in enumerate((.30, .42, .20))]
    plant(kinds, [(9.8, 19, 7.2), (12.6, 21.5, 8.6), (15.4, 25, 7.0), (-11.5, 22, 7.8), (-14.8, 25, 9.0), (-17.4, 29, 7.4), (21, 36, 7.6)] + crowd(44, 10, 52, 50, 98, 7) + crowd(40, -66, -16, 52, 102, 7) + crowd(34, -40, 60, 108, 150, 6.6))
if NAME == "xmas":
    x, y = 6.3, 27; z = ground(x, y) - .15; wall = Mat("wall"); wall = wall.out(wall.bsdf("#FFF4E6", .8, 0, .1)); roof = Mat("roof"); roof = roof.out(roof.bsdf("#F4F8FF", .7, .4, .1)); warm = glow("warm", "#FFC766", 3.2)
    def prism(w, d, h0, h1): return [(-w, -d, 0), (w, -d, 0), (w, d, 0), (-w, d, 0), (-w, -d, h0), (w, -d, h0), (w, d, h0), (-w, d, h0), (0, -d, h1), (0, d, h1)]
    def tri(name, co, polys, mat):
        me = bpy.data.meshes.new(name); me.from_pydata([tuple(c) for c in co], [], polys); me.materials.append(mat); me.update(); return me
    group = []
    P = prism(1.25, 2.0, 1.9, 3.1); group.append(tri("hall", P, [(0, 1, 5, 8, 4), (3, 7, 9, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5)], wall))
    R = [(-1.5, -2.2, 1.72), (0, -2.2, 3.24), (1.5, -2.2, 1.72), (1.5, 2.2, 1.72), (0, 2.2, 3.24), (-1.5, 2.2, 1.72)]; R += [(a, b, c + .16) for a, b, c in R]
    group.append(tri("roof", R, [(6, 7, 10, 11), (7, 8, 9, 10), (0, 1, 7, 6), (1, 2, 8, 7), (0, 6, 11, 5), (2, 3, 9, 8), (0, 5, 4, 1), (1, 4, 3, 2)], roof))
    q = .5; T = [(-q, -2.75, 0), (q, -2.75, 0), (q, -1.75, 0), (-q, -1.75, 0)]; T += [(a, b, 3.9) for a, b, _ in T] + [(0, -2.25, 6.1)]
    group.append(tri("tower", T, [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], wall)); S = [(a * 1.18, (b + 2.25) * 1.18 - 2.25, 3.86) for a, b, _ in T[:4]] + [(0, -2.25, 6.1)]
    group.append(tri("spire", S, [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (3, 2, 1, 0)], roof))
    def box(cx, cy, cz, sx, sy, sz): return [(cx + a * sx, cy + b * sy, cz + c * sz) for c in (-1, 1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    B = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7), (3, 2, 1, 0)]
    for dims in ((0, -2.25, 6.5, .05, .05, .48), (0, -2.25, 6.62, .25, .05, .05)): group.append(tri("cross", box(*dims), B, glow("gold", "#FFE3A0", 1.6)))
    def arch(cx, y, z0, w, h): a = np.linspace(0, math.pi, 12); return [(cx - w, y, z0), (cx + w, y, z0)] + [(cx + w * math.cos(t), y, z0 + h + w * math.sin(t)) for t in a]
    for cx, yy, z0, w, h in ((0, -2.77, .02, .26, .75), (0, -2.77, 2.5, .17, .45), (-.88, -2.02, .75, .17, .6), (.88, -2.02, .75, .17, .6)): group.append(tri("lit", arch(cx, yy, z0, w, h), [tuple(range(14))], warm))
    for k in range(3):
        cy = -1.1 + 1.15 * k; a = np.linspace(0, math.pi, 12)
        group.append(tri("side", [(-1.26, cy + .18, .7), (-1.26, cy - .18, .7)] + [(-1.26, cy - .18 * math.cos(t), 1.25 + .18 * math.sin(t)) for t in a], [tuple(range(14))], warm))
    for me in group: put(me, (x, y, z), 1.12, math.radians(24))
    lamp((x - 1.2, y - 5, z + 1.2), "#FFB65C", 260, .8); lamp((x - 3.4, y - 1, z + 1.2), "#FFB65C", 150, .6)
if NAME == "camp":
    kinds = [fir(f"fir{k}", "#2B4F6E", "#5C8AA0", 0, 30 + k) for k in range(3)]
    plant(kinds, [(10.5, 19, 7.6), (13.2, 21.5, 9.0), (16, 25, 7.4), (-11.8, 21, 8.2), (-15, 25, 9.4), (-18, 29, 7.6), (21, 35, 8)] + crowd(46, 10, 52, 48, 98, 7) + crowd(42, -66, -16, 50, 102, 7) + crowd(34, -40, 60, 108, 150, 6.6))
    side = lambda zz: float(np.interp(zz, [0, .3, .62, 1.0, 1.4, 1.9, 2.5], [1.56, 1.55, 1.50, 1.24, .92, .50, .04]))
    def tent(name, cloth, hot):
        """안에 등불을 켠 둥근 천막."""
        k, zs = 96, np.linspace(0, 2.5, 26); prof = [(side(zz), zz) for zz in zs]; a = np.linspace(0, 2 * math.pi, k, endpoint=False); co = []
        for rr, zz in prof: rib = 1 + .035 * np.cos(a * 12) * (rr > .1); co.append(np.stack([np.cos(a) * rr * rib, np.sin(a) * rr * rib, np.full(k, zz)], 1))
        f = [(s * k + b, s * k + (b + 1) % k, (s + 1) * k + (b + 1) % k, (s + 1) * k + b) for s in range(25) for b in range(k)]; co = np.concatenate(co)
        m = Mat(name); e = m.ramp(m.attr("h"), (0, hot), (.45, hot), (1, cloth)); return mesh(name, co, f, [m.out(m.bsdf(cloth, .8, .3, .1, emit=e, power=.75))], h=co[:, 2] / 2.5)
    def door(name):
        co = [(math.sin(t * .27 * (1 - (zz / 1.35) ** 3)) * side(zz) * 1.05, -math.cos(t * .27 * (1 - (zz / 1.35) ** 3)) * side(zz) * 1.05, zz) for zz in np.linspace(0, 1.35, 14) for t in np.linspace(-1, 1, 9)]
        return mesh(name, co, [(s * 9 + b, s * 9 + b + 1, (s + 1) * 9 + b + 1, (s + 1) * 9 + b) for s in range(13) for b in range(8)], [glow(name, "#FFE3A6", 1.5)])
    for k, (x, y, s, t, c, h) in enumerate([(-4.6, 23, 1.15, .32, "#FFF0DA", "#FFB45E"), (5.4, 22, 1.25, -.30, "#FFE9D2", "#FFAE58"), (9.2, 31, 1.2, -.4, "#F6EBDD", "#F9A95A")]):
        z = ground(x, y) - .1; put(tent(f"tent{k}", c, h), (x, y, z), s, t); put(door(f"door{k}"), (x, y, z), s, t); lamp((x + (.8 if x < 0 else -.8), y - 3.2, z + .9), "#FFB05A", 90, .6)
    x, y = .6, 20.5; z = ground(x, y)
    for k in range(9):
        a = rng.uniform(0, 6.28); d = rng.uniform(0, .16); hh = rng.uniform(.5, 1.15) * (1 - d * 2); pts = [(math.cos(a) * d + .10 * math.sin(q * 5 + k) * q, math.sin(a) * d, .1 + hh * 1.35 * q) for q in np.linspace(0, 1, 9)]
        c, f = tube(pts, [.13 * math.sin(math.pi * min(q * .8 + .18, 1)) + .004 for q in np.linspace(0, 1, 9)]); put(mesh(f"flame{k}", c, f, [glow(f"flame{k}", ("#FFD873", "#FF9A3D", "#FFF1B8")[k % 3], 2.2)]), (x, y, z), 1.5)
    lb = Mat("log"); lb = lb.out(lb.bsdf("#7A5240", .9, 0, .1))
    for k in range(5): a = k * 1.256; c, f = tube([(x * 0 + math.cos(a) * .52, math.sin(a) * .52, .02), (0, 0, .30)], [.075, .06]); put(mesh(f"log{k}", c, f, [lb]), (x, y, z), 1.5)
    lamp((x, y - .5, z + 1.0), "#FF9B45", 420, .5)

sun = bpy.data.lights.new("sun", "SUN"); sun.energy, col = LOOK["sun"]; sun.angle = .06; sun.color = srgb(col)[:3]
so = bpy.data.objects.new("sun", sun); sc.collection.objects.link(so); so.rotation_euler = Vector(LOOK["dirs"]).to_track_quat("-Z", "Y").to_euler()
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = srgb(LOOK["sky"][0]); bg.inputs[1].default_value = LOOK["sky"][1]
c = bpy.data.cameras.new("c"); cam = bpy.data.objects.new("c", c); sc.collection.objects.link(cam); sc.camera = cam
cam.location = (0, -3, max(ground(0, 7), ground(0, 14) - 2) + 8.5); c.lens = 34; c.clip_end = 1000; cam.rotation_euler = (math.radians(84), 0, 0); c.shift_y = .02
r = sc.render; r.engine = "CYCLES"; r.resolution_x, r.resolution_y = W, H; r.film_transparent = True
sc.cycles.samples = SPP; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 4; sc.view_settings.view_transform = "Standard"
r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGBA"; r.image_settings.color_depth = "16"; r.filepath = OUT; bpy.ops.render.render(write_still=True)
