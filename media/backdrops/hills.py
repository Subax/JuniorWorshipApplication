"""겹친 언덕과 밭이랑의 결. 사용: python hills.py 너비 높이 표본수 나올파일 [세로]"""
import sys, math
import numpy as np
import bpy
from mathutils import Vector

W, H, SPP, OUT = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
TALL = len(sys.argv) > 5 and sys.argv[5] == "tall"
SEED = int(sys.argv[6]) if len(sys.argv) > 6 else 3

def srgb(h):
    c = [int(h[i:i+2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c) + (1,)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
rng = np.random.default_rng(SEED)

def swell(x, y, scale, n, rng, stretch=1.0, turn=.5):
    """방향이 비슷한 물결 여러 개를 더한 부드러운 높낮이."""
    out = np.zeros_like(x)
    for _ in range(n):
        a = rng.normal(0, turn); k = 2 * math.pi / (scale * rng.uniform(.7, 1.45)); p = rng.uniform(0, 6.28)
        out += np.sin(k * (x * math.sin(a) / stretch + y * math.cos(a)) + p) * rng.uniform(.6, 1)
    return out / math.sqrt(n)

# 땅: x는 좌우, y는 멀어지는 방향
NX, NY = (1500, 1900) if W > 700 else (700, 900)
u = np.linspace(-1, 1, NX); v = np.linspace(0, 1, NY)
y = 6 + 210 * v ** 1.9
X = u[None, :] * (9 + y[:, None] * .75); Y = np.repeat(y[:, None], NX, 1)
wx = X + 5 * swell(X, Y, 60, 4, rng, 1, 1.2); wy = Y + 5 * swell(X, Y, 55, 4, rng, 1, 1.2)
big = swell(wx, wy, 34, 6, rng, 2.6, .55)
small = swell(wx, wy, 15, 5, rng, 2.2, .7)
amp = np.clip((Y + 6) / 30, .4, 1) * (1 + Y / 120)
Z = amp * (2.5 * big + .55 * small)
Z = Z + .9 * np.logaddexp(0, Z / .9) * .35          # 마루는 뾰족하지 않고 도톰하게
Z += Y * .012
me = bpy.data.meshes.new("land")
co = np.stack([X, Y, Z], -1).reshape(-1, 3).astype(np.float32)
i = np.arange((NY - 1) * NX).reshape(NY - 1, NX)[:, :-1].ravel()
quads = np.stack([i, i + 1, i + NX + 1, i + NX], 1).astype(np.int32)
me.vertices.add(len(co)); me.vertices.foreach_set("co", co.ravel())
me.loops.add(quads.size); me.loops.foreach_set("vertex_index", quads.ravel())
me.polygons.add(len(quads)); me.polygons.foreach_set("loop_start", np.arange(0, quads.size, 4, dtype=np.int32))
me.update(calc_edges=True); me.shade_smooth()
# 이랑: 비탈을 따라 휘어 흐르는 줄
rows = (wx * .55 + 2.2 * big * 2.2 + .22 * wy + 1.5 * swell(X, Y, 40, 3, rng, 1, 1.5))
at = me.attributes.new("rows", "FLOAT", "POINT"); at.data.foreach_set("value", rows.ravel().astype(np.float32))
at = me.attributes.new("lift", "FLOAT", "POINT"); at.data.foreach_set("value", (Z / amp / 2.5).ravel().astype(np.float32))
land = bpy.data.objects.new("land", me); sc.collection.objects.link(land)

mat = bpy.data.materials.new("land"); mat.use_nodes = True
nt = mat.node_tree; N, L = nt.nodes, nt.links; N.clear()
def node(t, **kw):
    n = N.new(t)
    for k, val in kw.items(): setattr(n, k, val)
    return n
def math_(op, a, b=None, clamp=False):
    n = node("ShaderNodeMath", operation=op, use_clamp=clamp)
    for s, val in zip(n.inputs, (a, b)):
        if val is None: continue
        if isinstance(val, (int, float)): s.default_value = val
        else: L.new(val, s)
    return n.outputs[0]
def ramp(fac, stops, ease="EASE"):
    n = node("ShaderNodeValToRGB"); n.color_ramp.interpolation = ease
    e = n.color_ramp.elements
    while len(e) < len(stops): e.new(.5)
    for el, (p, c) in zip(e, stops): el.position, el.color = p, srgb(c)
    L.new(fac, n.inputs[0]); return n.outputs[0]
rowsn = node("ShaderNodeAttribute", attribute_name="rows").outputs["Fac"]
lift = node("ShaderNodeAttribute", attribute_name="lift").outputs["Fac"]
cam = node("ShaderNodeCameraData").outputs["View Z Depth"]
far = math_("DIVIDE", cam, 215, True)
pos = node("ShaderNodeNewGeometry").outputs["Position"]
tex = node("ShaderNodeTexNoise"); L.new(pos, tex.inputs["Vector"]); tex.inputs["Scale"].default_value = .9; tex.inputs["Detail"].default_value = 3
grain = tex.outputs[0]
fuzz = node("ShaderNodeTexNoise"); L.new(pos, fuzz.inputs["Vector"]); fuzz.inputs["Scale"].default_value = 9; fuzz.inputs["Detail"].default_value = 4
wave = math_("SINE", math_("ADD", math_("MULTIPLY", rowsn, 15), math_("MULTIPLY", grain, 1.6)))
nearby = math_("SUBTRACT", 1, math_("MULTIPLY", far, 2.6), True)
wave01 = math_("ADD", math_("MULTIPLY", wave, .5), .5)
near_base = ramp(math_("ADD", math_("MULTIPLY", lift, .28), .5, True), [(0, "#139A63"), (.45, "#3FBF52"), (.8, "#8EDB4C"), (1, "#C6EE5E")])
far_base = ramp(math_("ADD", math_("MULTIPLY", lift, .28), .5, True), [(0, "#2FB59A"), (.5, "#66CFA2"), (1, "#B9EE9A")])
mixc = node("ShaderNodeMix", data_type="RGBA"); L.new(math_("POWER", far, .7), mixc.inputs[0]); L.new(near_base, mixc.inputs[6]); L.new(far_base, mixc.inputs[7])
dark = node("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY"); dark.inputs[7].default_value = srgb("#B5DDB0")
L.new(math_("MULTIPLY", math_("MULTIPLY", math_("SUBTRACT", 1, wave01), .5), nearby), dark.inputs[0]); L.new(mixc.outputs[2], dark.inputs[6])
bump = node("ShaderNodeBump"); bump.inputs["Strength"].default_value = .5; bump.inputs["Distance"].default_value = .07
L.new(math_("MULTIPLY", math_("ADD", wave01, math_("MULTIPLY", fuzz.outputs[0], .35)), nearby), bump.inputs["Height"])
bsdf = node("ShaderNodeBsdfPrincipled"); L.new(dark.outputs[2], bsdf.inputs["Base Color"]); L.new(bump.outputs[0], bsdf.inputs["Normal"])
bsdf.inputs["Roughness"].default_value = .62; bsdf.inputs["Specular IOR Level"].default_value = .25
bsdf.inputs["Sheen Weight"].default_value = .55; bsdf.inputs["Sheen Roughness"].default_value = .35; bsdf.inputs["Sheen Tint"].default_value = srgb("#FFF3B0")
# 안개: 멀수록, 골짜기일수록 짙다. 해 쪽은 금빛.
geo = node("ShaderNodeNewGeometry"); sep = node("ShaderNodeSeparateXYZ"); L.new(geo.outputs["Position"], sep.inputs[0])
win = node("ShaderNodeTexCoord").outputs["Window"]; ws = node("ShaderNodeSeparateXYZ"); L.new(win, ws.inputs[0])
fogc = ramp(ws.outputs[0], [(0, "#FFF9C4"), (.3, "#F4FCD6"), (.65, "#DDF6E6"), (1, "#CDEFEA")])
low = math_("SUBTRACT", .5, math_("MULTIPLY", lift, .5), True)
fog = math_("ADD", math_("MULTIPLY", math_("POWER", far, .72), .98), math_("MULTIPLY", math_("MULTIPLY", low, math_("POWER", far, .45)), .5), True)
em = node("ShaderNodeEmission"); L.new(fogc, em.inputs[0]); em.inputs[1].default_value = 1
ms = node("ShaderNodeMixShader"); L.new(fog, ms.inputs[0]); L.new(bsdf.outputs[0], ms.inputs[1]); L.new(em.outputs[0], ms.inputs[2])
o = node("ShaderNodeOutputMaterial"); L.new(ms.outputs[0], o.inputs[0])
me.materials.append(mat)

# 빛
sun = bpy.data.lights.new("sun", "SUN"); sun.energy = 5.4; sun.angle = .06; sun.color = (1, .87, .6)
so = bpy.data.objects.new("sun", sun); sc.collection.objects.link(so)
so.rotation_euler = Vector((.80, -.50, -.34)).to_track_quat("-Z", "Y").to_euler()
world = bpy.data.worlds.new("w"); sc.world = world; world.use_nodes = True
bg = world.node_tree.nodes["Background"]; bg.inputs[0].default_value = srgb("#BFF3DC"); bg.inputs[1].default_value = .5

c = bpy.data.cameras.new("c"); co_ = bpy.data.objects.new("c", c); sc.collection.objects.link(co_); sc.camera = co_
co_.location = (0, -3, 11.5 if not TALL else 12.5)
c.sensor_fit = "HORIZONTAL" if not TALL else "VERTICAL"
c.lens = 34 if not TALL else 30
c.clip_end = 1000
co_.rotation_euler = (math.radians(84 if not TALL else 85), 0, 0)
c.shift_y = .02 if not TALL else .06

r = sc.render; r.engine = "CYCLES"; r.resolution_x, r.resolution_y = W, H; r.film_transparent = True
sc.cycles.samples = SPP; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 4
sc.view_settings.view_transform = "Standard"
r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGBA"; r.image_settings.color_depth = "16"
r.threads_mode = "FIXED"; r.threads = 4
r.filepath = OUT; bpy.ops.render.render(write_still=True)
