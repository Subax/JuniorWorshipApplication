"""여름 바다. python sea.py 너비 높이 표본수 나올파일"""
import sys, math
import numpy as np
import bpy
from mathutils import Vector
W, H, SPP, OUT = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
def srgb(h):
    c = [int(h[i:i+2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c) + (1,)
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; rng = np.random.default_rng(3)
def swell(x, y, scale, n, turn, lean=0):
    out = np.zeros_like(x)
    for _ in range(n):
        a = rng.normal(lean, turn); k = 2 * math.pi / (scale * rng.uniform(.6, 1.5)); s = np.sin(k * (x * math.sin(a) + y * math.cos(a)) + rng.uniform(0, 6.28)); out += (1 - np.abs(s)) ** 1.6 * 1.6 - .8
    return out / math.sqrt(n)
soft = lambda x, y, s, n: sum(np.sin(2 * math.pi / (s * rng.uniform(.6, 1.5)) * (x * math.cos(a) + y * math.sin(a)) + rng.uniform(0, 6.28)) for a in rng.uniform(0, 6.28, n)) / math.sqrt(n)
NX, NY = (1500, 2000) if W > 900 else (800, 1100)
u = np.linspace(-1, 1, NX); ys = 5 + 700 * np.linspace(0, 1, NY) ** 2.6
X = u[None, :] * (8 + ys[:, None] * .72); Y = np.repeat(ys[:, None], NX, 1)
d = Y - (15.5 - .42 * X + 1.3 * np.sin(X * .33 + .6) + .5 * soft(X, Y, 7, 4))         # 물가에서 바다 쪽으로의 거리
off = np.clip(d / 14, 0, 1); calm = 1 / (1 + Y / 90)
roll = np.exp(-((d - 7.2 - .7 * soft(X, Y, 16, 4)) / .85) ** 2) + .8 * np.exp(-((d - 15 - 1.2 * soft(X, Y, 22, 4)) / 1.2) ** 2)
Z = np.where(d < 0, -d * .10 + .015 * soft(X, Y, 1.4, 5), 0) + off * (.30 * swell(X, Y, 7, 7, .5, -.35) + .10 * swell(X, Y, 2.2, 7, .8, -.35)) * calm + .55 * roll * (Y < 90)
foam = np.exp(-(np.clip(np.abs(d - .25) - .25, 0, 9) / .28) ** 2) + .75 * np.where((d > .4) & (d < 3.6), (1 - (d - .4) / 3.2) ** 1.3, 0) + 1.0 * np.exp(-(np.clip(np.abs(d - 6.7) - .3, 0, 9) / .5) ** 2) * (Y < 90) + .7 * np.exp(-((d - 14.4) / .7) ** 2) * (Y < 90)
me = bpy.data.meshes.new("sea"); co = np.stack([X, Y, Z], -1).reshape(-1, 3).astype(np.float32); i = np.arange((NY - 1) * NX).reshape(NY - 1, NX)[:, :-1].ravel(); q = np.stack([i, i + 1, i + NX + 1, i + NX], 1).astype(np.int32)
me.vertices.add(len(co)); me.vertices.foreach_set("co", co.ravel()); me.loops.add(q.size); me.loops.foreach_set("vertex_index", q.ravel()); me.polygons.add(len(q)); me.polygons.foreach_set("loop_start", np.arange(0, q.size, 4, dtype=np.int32)); me.update(calc_edges=True); me.shade_smooth()
for k, v in (("d", d), ("foam", foam)): me.attributes.new(k, "FLOAT", "POINT").data.foreach_set("value", v.ravel().astype(np.float32))
m = bpy.data.materials.new("sea"); m.use_nodes = True; N, L = m.node_tree.nodes, m.node_tree.links; N.clear()
def node(t, **kw):
    n = N.new(t); [setattr(n, k, v) for k, v in kw.items()]; return n
def M(op, a, b=None, clamp=False):
    n = node("ShaderNodeMath", operation=op, use_clamp=clamp)
    for s, v in zip(n.inputs, (a, b)):
        if v is None: continue
        if isinstance(v, (int, float)): s.default_value = v
        else: L.new(v, s)
    return n.outputs[0]
def ramp(f, *st):
    n = node("ShaderNodeValToRGB"); n.color_ramp.interpolation = "EASE"; e = n.color_ramp.elements
    while len(e) < len(st): e.new(.5)
    for el, (p, c) in zip(e, st): el.position, el.color = p, srgb(c)
    L.new(f, n.inputs[0]); return n.outputs[0]
def mix(f, a, b):
    n = node("ShaderNodeMix", data_type="RGBA"); L.new(f, n.inputs[0])
    for s, v in ((n.inputs[6], a), (n.inputs[7], b)): (setattr(s, "default_value", srgb(v)) if isinstance(v, str) else L.new(v, s))
    return n.outputs[2]
attr = lambda k: node("ShaderNodeAttribute", attribute_name=k).outputs["Fac"]
dist, pos = attr("d"), node("ShaderNodeNewGeometry").outputs["Position"]
water = ramp(M("DIVIDE", dist, 60, True), (0, "#E2FBEF"), (.05, "#A9F0DF"), (.16, "#5FDCD0"), (.40, "#35B9CC"), (1, "#3FA3CB"))
sand = ramp(M("MULTIPLY", M("MULTIPLY", dist, -1), .16, True), (0, "#E9D3A8"), (.35, "#F7E4BD"), (1, "#FFF2D3"))
is_sand = M("SUBTRACT", 1, M("MULTIPLY", M("ADD", dist, .15), 5, True), True)
vor = node("ShaderNodeTexVoronoi", feature="DISTANCE_TO_EDGE"); vor.inputs["Scale"].default_value = 1.5
warp = node("ShaderNodeTexNoise"); warp.inputs["Scale"].default_value = .9; warp.inputs["Detail"].default_value = 4; L.new(pos, warp.inputs["Vector"]); va = node("ShaderNodeVectorMath", operation="ADD"); L.new(pos, va.inputs[0]); L.new(warp.outputs[1], va.inputs[1]); L.new(va.outputs[0], vor.inputs["Vector"])
lace = M("SUBTRACT", 1, M("MULTIPLY", vor.outputs[0], 5.5), True); fo = attr("foam")
fm = M("MULTIPLY", M("SUBTRACT", M("ADD", fo, M("MULTIPLY", lace, .55)), .72, True), 3.2, True); fm = M("MULTIPLY", fm, M("MULTIPLY", fo, 2.2, True))
col = mix(fm, mix(is_sand, water, sand), "#FFFFFF")
b1 = node("ShaderNodeTexNoise"); b1.inputs["Scale"].default_value = 2.4; b1.inputs["Detail"].default_value = 5; mp = node("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (.55, 1.7, 1); L.new(pos, mp.inputs[0]); L.new(mp.outputs[0], b1.inputs["Vector"])
bump = node("ShaderNodeBump"); bump.inputs["Strength"].default_value = .45; bump.inputs["Distance"].default_value = .16; L.new(M("MULTIPLY", b1.outputs[0], M("SUBTRACT", 1, M("MULTIPLY", is_sand, .85))), bump.inputs["Height"])
p = node("ShaderNodeBsdfPrincipled"); L.new(col, p.inputs["Base Color"]); L.new(bump.outputs[0], p.inputs["Normal"]); L.new(M("ADD", M("MULTIPLY", M("MAXIMUM", is_sand, fm), .6), .13), p.inputs["Roughness"]); p.inputs["Specular IOR Level"].default_value = .5
far = M("DIVIDE", node("ShaderNodeCameraData").outputs["View Z Depth"], 620, True); sx = node("ShaderNodeSeparateXYZ"); L.new(node("ShaderNodeTexCoord").outputs["Window"], sx.inputs[0])
e = node("ShaderNodeEmission"); L.new(ramp(sx.outputs[0], (0, "#FFF6DA"), (.35, "#F0FAEC"), (.7, "#CFF1F2"), (1, "#BFE9F4")), e.inputs[0]); ms = node("ShaderNodeMixShader"); L.new(M("MULTIPLY", M("POWER", far, .6), .92), ms.inputs[0]); L.new(p.outputs[0], ms.inputs[1]); L.new(e.outputs[0], ms.inputs[2]); L.new(ms.outputs[0], node("ShaderNodeOutputMaterial").inputs[0]); me.materials.append(m)
sc.collection.objects.link(bpy.data.objects.new("sea", me))
# 돛단배
def flat(name, co, faces, color, turn, at, s):
    k = bpy.data.meshes.new(name); k.from_pydata(co, [], faces); mt = bpy.data.materials.new(name); mt.use_nodes = True; bs = mt.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = srgb(color); bs.inputs["Emission Color"].default_value = srgb(color); bs.inputs["Emission Strength"].default_value = .25; k.materials.append(mt); k.shade_smooth()
    ob = bpy.data.objects.new(name, k); sc.collection.objects.link(ob); ob.location = at; ob.scale = (s,) * 3; ob.rotation_euler = (0, .05, turn)
def sail(a, b, c, belly, n=14):
    a, b, c = map(np.array, (a, b, c)); co, idx = [], {}
    for r in range(n + 1):
        for k in range(r + 1): f = r / n; g = k / r if r else 0; pt = a + (b - a) * f * (1 - g) + (c - a) * f * g; idx[r, k] = len(co); co.append((pt[0], pt[1] + belly * math.sin(math.pi * f) * math.sin(math.pi * (g * .9 + .05)), pt[2]))
    return co, [t for r in range(n) for k in range(r + 1) for t in ([(idx[r, k], idx[r + 1, k], idx[r + 1, k + 1])] + ([(idx[r, k], idx[r + 1, k + 1], idx[r, k + 1])] if k < r else []))]
at, s, turn = (22, 62, -.1), 1.35, .25
flat("main", *sail((0, 0, 6.6), (0, 0, .95), (-2.9, 0, .95), .5), "#FFFDF6", turn, at, s); flat("jib", *sail((.12, 0, 6.0), (2.6, 0, .8), (.25, 0, .95), .4), "#FFD9A8", turn, at, s)
hull = [(x, y * (1 - abs(x / 2.9) ** 2.4) * w, z + .12 * (x / 2.9) ** 2) for z, w in ((.72, .75), (0, .42)) for y in (-1, 1) for x in np.linspace(-2.7, 2.9, 14)]; K = 14
flat("hull", hull, [(k, k + 1, 2 * K + k + 1, 2 * K + k) for k in range(K - 1)] + [(K + k + 1, K + k, 3 * K + k, 3 * K + k + 1) for k in range(K - 1)] + [(k, K + k, K + k + 1, k + 1) for k in range(K - 1)], "#FFFFFF", turn, at, s)
flat("mast", [(-.05, 0, .5), (.05, 0, .5), (.03, 0, 6.9), (-.03, 0, 6.9)], [(0, 1, 2, 3)], "#C9A27A", turn, at, s)
sun = bpy.data.lights.new("s", "SUN"); sun.energy = 2.3; sun.angle = .05; sun.color = (1, .92, .76); so = bpy.data.objects.new("s", sun); sc.collection.objects.link(so); so.rotation_euler = Vector((.46, -.70, -.46)).to_track_quat("-Z", "Y").to_euler()
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; N, L = w.node_tree.nodes, w.node_tree.links; z = N.new("ShaderNodeSeparateXYZ"); L.new(N.new("ShaderNodeTexCoord").outputs["Generated"], z.inputs[0]); r = N.new("ShaderNodeValToRGB")
for el, (pp, c) in zip([*r.color_ramp.elements, r.color_ramp.elements.new(.2)], ((0, "#FFF3D8"), (1, "#8FD3F0"), (.22, "#D5F2F4"))): el.position, el.color = pp, srgb(c)
L.new(z.outputs[2], r.inputs[0]); L.new(r.outputs[0], N["Background"].inputs[0]); N["Background"].inputs[1].default_value = .8
c = bpy.data.cameras.new("c"); cam = bpy.data.objects.new("c", c); sc.collection.objects.link(cam); sc.camera = cam; cam.location = (0, -1, 6.4); c.lens = 32; c.clip_end = 3000; cam.rotation_euler = (math.radians(83.5), 0, 0); c.shift_y = .01
r = sc.render; r.engine = "CYCLES"; r.resolution_x, r.resolution_y = W, H; r.film_transparent = True; sc.cycles.samples = SPP; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 4; sc.cycles.sample_clamp_indirect = 2; sc.view_settings.view_transform = "Standard"
r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGBA"; r.image_settings.color_depth = "16"; r.filepath = OUT; bpy.ops.render.render(write_still=True)
