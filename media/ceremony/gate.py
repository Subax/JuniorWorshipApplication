"""블렌더로 만드는 언덕 위의 문. render(카메라 줄, 열린 정도) 로 색, 투명도, 거리를 한 파일에 담는다."""

import math
import struct
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise

W, H = 1600, 900


def reset(samples: int, size: tuple[int, int] = (W, H)) -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.preferences.addon_enable(module="cycles")
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold = samples, True, 0.03
    c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 5, 2, 3, 0
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect = 6
    scene.render.use_persistent_data = True
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.view_settings.view_transform = "Raw"
    scene.camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    scene.collection.objects.link(scene.camera)
    scene.camera.data.clip_end = 5000
    bpy.context.view_layer.use_pass_z = True
    return scene


def surroundings(scene, pixels: np.ndarray, strength: float = 1.0) -> None:
    """하늘 렌더러가 그린 둥근 하늘을 빛으로 쓴다. 해는 따로 비추므로 밝기를 자른다."""
    high, wide = pixels.shape[:2]
    image = bpy.data.images.new("sky", wide, high, float_buffer=True)
    image.colorspace_settings.name = "Linear Rec.709"
    image.pixels.foreach_set(np.dstack([np.minimum(pixels, 6), np.ones((high, wide))])[::-1].astype("f4").ravel())
    scene.world = bpy.data.worlds.new("sky")
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    picture = tree.nodes.new("ShaderNodeTexEnvironment")
    picture.image = image
    turn, at = tree.nodes.new("ShaderNodeMapping"), tree.nodes.new("ShaderNodeTexCoord")
    turn.inputs["Rotation"].default_value = (0, 0, 0)
    tree.links.new(at.outputs["Generated"], turn.inputs["Vector"])
    tree.links.new(turn.outputs["Vector"], picture.inputs["Vector"])
    back = next(node for node in tree.nodes if node.type == "BACKGROUND")
    tree.links.new(picture.outputs["Color"], back.inputs["Color"])
    back.inputs["Strength"].default_value = strength


def material(name: str, color, *, metal: float = 0, rough: float = 0.6, bump: float = 0, scale: float = 1, dirt: float = 0, second=None, glow: float = 0):
    made = bpy.data.materials.new(name)
    made.use_nodes = True
    tree, new = made.node_tree, made.node_tree.nodes.new
    shade = next(node for node in tree.nodes if node.type == "BSDF_PRINCIPLED")
    shade.inputs["Base Color"].default_value = (*color, 1)
    shade.inputs["Metallic"].default_value = metal
    shade.inputs["Roughness"].default_value = rough
    if glow:
        shade.inputs["Emission Color"].default_value = (*color, 1)
        shade.inputs["Emission Strength"].default_value = glow
    if bump or dirt or second:
        place = new("ShaderNodeTexCoord")
        grain = new("ShaderNodeTexNoise")
        grain.inputs["Scale"].default_value, grain.inputs["Detail"].default_value, grain.inputs["Roughness"].default_value = scale, 9, 0.62
        tree.links.new(place.outputs["Object"], grain.inputs["Vector"])
    if bump:
        relief = new("ShaderNodeBump")
        relief.inputs["Strength"].default_value, relief.inputs["Distance"].default_value = bump, 0.25
        tree.links.new(grain.outputs["Fac"], relief.inputs["Height"])
        tree.links.new(relief.outputs["Normal"], shade.inputs["Normal"])
    if dirt or second:
        wide = new("ShaderNodeTexNoise")
        wide.inputs["Scale"].default_value, wide.inputs["Detail"].default_value = scale * 0.13, 6
        tree.links.new(place.outputs["Object"], wide.inputs["Vector"])
        ramp = new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.38, 0.66
        ramp.color_ramp.elements[0].color = (*(second or [v * (1 - dirt) for v in color]), 1)
        ramp.color_ramp.elements[1].color = (*color, 1)
        tree.links.new(wide.outputs["Fac"], ramp.inputs["Fac"])
        tree.links.new(ramp.outputs["Color"], shade.inputs["Base Color"])
    return made


def mesh(name: str, points, faces, look, smooth: bool = False, bevel: float = 0):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], faces)
    data.materials.append(look)
    if smooth:
        data.shade_smooth()
    thing = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(thing)
    if bevel:
        edge = thing.modifiers.new("bevel", "BEVEL")
        edge.width, edge.segments, edge.limit_method = bevel, 2, "ANGLE"
    return thing


def box(at, size, look, bevel: float = 0.12):
    x, y, z = (v / 2 for v in size)
    corners = [(a * x + at[0], b * y + at[1], c * z + at[2]) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
    return mesh("box", corners, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], look, bevel=bevel)


def lathe(at, outline, look, sides: int = 48, flutes: int = 0):
    """옆모습 (반지름, 높이)을 돌려 기둥이나 컵을 만든다."""
    points, faces = [], []
    for radius, z in outline:
        for i in range(sides):
            angle = i / sides * math.tau
            r = radius * (1 - (0.055 * abs(math.sin(angle * flutes / 2)) if flutes and 0.05 < (z - outline[0][1]) / (outline[-1][1] - outline[0][1]) < 0.95 else 0))
            points.append((at[0] + r * math.cos(angle), at[1] + r * math.sin(angle), at[2] + z))
    for k in range(len(outline) - 1):
        for i in range(sides):
            j = (i + 1) % sides
            faces.append((k * sides + i, k * sides + j, (k + 1) * sides + j, (k + 1) * sides + i))
    return mesh("lathe", points, faces, look, smooth=True)


def arch(half: float, spring: float, steps: int = 40):
    """문 모양의 윤곽선: 아래 왼쪽부터 시계 방향."""
    return [(-half, 0)] + [(-half * math.cos(i / steps * math.pi), spring + half * 1.12 * math.sin(i / steps * math.pi)) for i in range(steps + 1)] + [(half, 0)]


def band(inner, outer, front: float, back: float, base: float, look, bevel: float = 0.1):
    """두 윤곽선 사이를 채운 띠. 아치의 테두리와 벽에 쓴다."""
    n = len(inner)
    points = [(x, y, z + base) for y in (front, back) for line in (inner, outer) for x, z in line]
    faces = []
    for i in range(n - 1):
        a, b, c, d = i, i + 1, n + i + 1, n + i
        faces += [(a, b, c, d), (2 * n + d, 2 * n + c, 2 * n + b, 2 * n + a), (b, a, 2 * n + a, 2 * n + b), (d, c, 2 * n + c, 2 * n + d)]
    faces += [(0, n, 3 * n, 2 * n), (n - 1, 3 * n - 1, 4 * n - 1, 2 * n - 1)]
    return mesh("band", points, faces, look, bevel=bevel)


def leaf(at, length: float, side: int, look, lean: float = 1.0):
    """새싹의 잎 한 장. 앞에서 볼 때 잎의 모양이 보이고, 가운데가 접힌다."""
    rows, cols, points, faces = 28, 17, [], []
    spine = lambda t: (length * lean * (0.28 * t + 0.52 * t * t), length * (0.86 * t - 0.16 * t * t))  # noqa: E731
    for i in range(rows + 1):
        t = i / rows
        (x, z), (x1, z1), (x0, z0) = spine(t), spine(t + 0.01), spine(t - 0.01)
        size = math.hypot(x1 - x0, z1 - z0)
        across = (-(z1 - z0) / size, (x1 - x0) / size)
        width = length * 0.30 * max(0.0, math.sin(math.pi * t**0.86)) ** 0.8
        for j in range(cols):
            s = j / (cols - 1) * 2 - 1
            points.append((at[0] + side * (x + across[0] * s * width), at[1] - width * (0.75 * abs(s) ** 1.3 - 0.2) - length * 0.22 * t * t, at[2] + z + across[1] * s * width))
    for i in range(rows):
        for j in range(cols - 1):
            a = i * cols + j
            faces.append((a, a + 1, a + cols + 1, a + cols))
    made = mesh("leaf", points, faces, look, smooth=True)
    solid = made.modifiers.new("solid", "SOLIDIFY")
    solid.thickness, solid.offset = length * 0.03, 0
    return made


def sprout(at, size: float, look):
    lathe(at, [(size * 0.10, 0), (size * 0.075, size * 0.2), (size * 0.05, size * 0.42), (size * 0.03, size * 0.46)], look, 24)
    top = (at[0], at[1], at[2] + size * 0.40)
    return [leaf(top, size * 0.80, 1, look, 0.72), leaf(top, size * 0.62, -1, look, 0.86)]


def column(x: float, y: float, z: float, tall: float, radius: float, stone, gold):
    box((x, y, z + 0.4), (radius * 3, radius * 3, 0.8), stone)
    lathe((x, y, z + 0.8), [(radius * 1.35, 0), (radius * 1.42, 0.25), (radius * 1.35, 0.5), (radius * 1.1, 0.6), (radius * 1.2, 0.85), (radius * 1.05, 1.05)], gold)
    lathe((x, y, z + 1.8), [(radius * (1 - 0.14 * t), t * (tall - 4.6)) for t in (0, 0.049, 0.051, 0.3, 0.6, 0.949, 0.951, 1)], stone, 120, 20)
    cap = z + tall - 2.8
    lathe((x, y, cap), [(radius * 0.9, 0), (radius * 1.0, 0.15), (radius * 0.9, 0.3), (radius * 0.95, 0.8), (radius * 1.15, 1.4), (radius * 1.55, 1.9), (radius * 1.5, 2.0)], gold)
    box((x, y, cap + 2.4), (radius * 3.3, radius * 3.3, 0.8), stone)


def land(x: float, y: float) -> float:
    far = math.hypot(x, y)
    fall = max(0.0, far - 56)
    crag = abs(noise.noise(Vector((x / 21, y / 21, 9)))) * 15 + abs(noise.noise(Vector((x / 8, y / 8, 4)))) * 5
    rough = noise.fractal(Vector((x / 46, y / 46, 3.1)), 0.9, 2.1, 6) * 13
    k = min(1.0, fall / 22)
    return -0.3 - 1.05 * fall ** 0.98 + (rough + crag) * k


def build_gate(scene) -> dict:
    stone = material("stone", (0.70, 0.62, 0.53), rough=0.62, bump=0.35, scale=2.2, dirt=0.38)
    pale = material("pale", (0.82, 0.75, 0.65), rough=0.5, bump=0.22, scale=3.0, dirt=0.25)
    gold = material("gold", (1.0, 0.62, 0.22), metal=1, rough=0.24, bump=0.05, scale=1.4)
    bronze = material("bronze", (0.52, 0.28, 0.10), metal=1, rough=0.36, bump=0.10, scale=1.7, dirt=0.5)
    ground = material("ground", (0.20, 0.23, 0.07), rough=0.95, bump=1.0, scale=0.55, second=(0.36, 0.28, 0.20))
    tree_ = material("tree", (0.028, 0.055, 0.022), rough=0.9, bump=1.0, scale=1.6)
    # 땅
    n, half = 300, 170
    spots = [(half * (2 * i / n - 1), half * (2 * j / n - 1)) for j in range(n + 1) for i in range(n + 1)]
    mesh("land", [(x, y, land(x, y)) for x, y in spots], [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i) for j in range(n) for i in range(n)], ground, smooth=True)
    # 바닥과 계단
    lathe((0, 0, -3), [(0.1, 3.3), (52, 3.3), (53, 3.0), (53, 0)], stone, 128)
    lathe((0, 0, -3), [(44, 3.33), (45.6, 3.36), (45.8, 3.3)], gold, 128)
    for i in range(16):
        box((0, -4 - (15 - i) * 1.15 / 2 + 3, 0.3 + i * 0.5 + 0.25), (52 - i * 0.55, 34 + (15 - i) * 1.15 * 1, 0.5), pale if i % 2 else stone, 0.05)
    base = 8.3
    hole = arch(8, 19)
    # 벽: 문 구멍을 둘러싼 돌
    wide, tall = 19, 37
    outer = []
    for x, z in hole:
        if z <= 0.01:
            outer.append((math.copysign(wide, x), 0))
            continue
        k = min(wide / max(abs(x), 1e-3), (tall - 14) / max(z - 14, 1e-3) if z > 14 else 1e9)
        outer.append((x * k, 14 + (z - 14) * k if z > 14 else z * 1.0))
    band(hole, outer, -4.5, 4.5, base, stone, 0.05)
    for grow, front, look in ((1.0, -5.0, gold), (1.9, -4.85, pale), (2.6, -5.05, gold)):
        inner = arch(8 + grow - (0.55 if look is gold else 0.9), 19)
        band(inner, arch(8 + grow, 19), front, -4.4, base, look, 0.08)
    band(arch(7.55, 19), arch(10.5, 19), 3.75, 4.6, base, stone, 0)  # 문짝 뒤의 문틀
    # 문 둘레의 기둥
    for side in (-1, 1):
        for x in (12.4, 16.6):
            column(side * x, -7.2, base, 28, 1.35, pale, gold)
        box((side * 14.5, -6.5, base + 29.2), (9.6, 6, 2.4), stone)
        box((side * 14.5, -6.6, base + 30.7), (10.4, 6.6, 0.7), gold)
        for i in range(5):  # 뒤쪽으로 휘는 줄기둥
            angle = 0.42 + i * 0.235
            x, y = side * (44 * math.sin(angle) + 4), 10 - 44 * math.cos(angle) + 26
            column(x, y, 0.3, 21, 1.1, pale, gold)
            if i:
                old = angle - 0.235
                a, b = Vector((side * (44 * math.sin(old) + 4), 36 - 44 * math.cos(old), 0)), Vector((x, y, 0))
                beam = box((0, 0, 0), ((b - a).length + 3, 3.4, 1.7), stone)
                trim = box((0, 0, 1.15), ((b - a).length + 3.4, 4.0, 0.6), gold)
                for part in (beam, trim):
                    part.matrix_world = Matrix.Translation(((a.x + b.x) / 2, (a.y + b.y) / 2, 22.1)) @ Matrix.Rotation(math.atan2(b.y - a.y, b.x - a.x), 4, "Z")
    # 지붕 띠와 꼭대기의 새싹
    for z, w, d, h, look in ((37.6, 41, 12, 1.4, pale), (38.7, 42.5, 13.2, 0.9, gold), (40.2, 40, 11.5, 2.2, stone), (41.7, 41.4, 12.4, 0.8, gold), (43.6, 27, 9.5, 3.0, stone), (45.4, 28.2, 10.2, 0.7, gold), (47.0, 15, 8, 2.6, stone), (48.5, 16, 8.6, 0.5, gold)):
        box((0, 0, base + z), (w, d, h), look)
    lathe((0, 0, base + 48.7), [(3.4, 0), (3.6, 0.5), (2.2, 0.9), (1.8, 1.6), (2.3, 2.0), (1.0, 2.6)], gold)
    sprout((0, 0, base + 50.8), 14, gold)
    for side in (-1, 1):
        lathe((side * 17.4, -1, base + 42.1), [(1.7, 0), (1.9, 0.4), (0.8, 0.9), (0.6, 2.2), (1.4, 3.0), (2.4, 4.4), (2.6, 5.2), (2.2, 5.2), (1.2, 4.2)], gold)
    # 문짝 두 장: 경첩이 있는 빈 물체에 묶어서 연다.
    doors = []
    for side in (-1, 1):
        hinge = bpy.data.objects.new("hinge", None)
        scene.collection.objects.link(hinge)
        hinge.location = (side * 8, 2.6, base)
        edge = [(x, z) for x, z in arch(7.95, 19) if x * side >= -1e-6]
        ring = edge if side < 0 else edge[::-1]
        ring = [*ring, (0.06 * side, ring[-1][1]), (0.06 * side, 0)] if abs(ring[-1][0]) > 0.1 else [*ring, (0, 0)]
        m = len(ring)
        plate = mesh("door", [(x, y, z) for y in (0, 0.9) for x, z in ring], [tuple(range(m)), tuple(range(2 * m - 1, m - 1, -1)), *[(i, (i + 1) % m, m + (i + 1) % m, m + i) for i in range(m)]], bronze)
        parts = [plate]
        for row in range(4):
            z = 2.9 + row * 5.2
            for grow, thick, look in ((0, 0.35, gold), (0.55, 0.22, bronze), (0.95, 0.30, gold)):
                w, h = 5.6 - grow * 2, 4.4 - grow * 2
                for dx, dz, sx, sz in ((0, h / 2, w, 0.26), (0, -h / 2, w, 0.26), (w / 2, 0, 0.26, h), (-w / 2, 0, 0.26, h)):
                    parts.append(box((side * 4 + dx, -thick / 2, z + dz), (sx + 0.26, thick, sz + 0.26), look, 0.06))
            knob = lathe((0, 0, 0), [(0.02, 0.62), (0.4, 0.56), (0.72, 0.3), (0.85, 0.0)], gold, 32)
            knob.matrix_world = Matrix.Translation((side * 4, 0, z)) @ Matrix.Rotation(math.pi / 2, 4, "X")
            parts.append(knob)
            for turn in range(8):
                petal = lathe((0, 0, 0), [(0.02, 0.0), (0.22, 0.25), (0.26, 0.5), (0.02, 0.95)], gold, 12)
                petal.matrix_world = Matrix.Translation((side * 4, -0.12, z)) @ Matrix.Rotation(turn * math.tau / 8, 4, "Y") @ Matrix.Translation((0, 0, 0.85))
                parts.append(petal)
        for grow, look in ((0.0, gold), (0.9, gold)):  # 위쪽의 둥근 칸
            curve = [(side * (1.3 + grow * 0.8 + (5.3 - grow * 1.7) * math.sin(k / 16 * math.pi / 2)), 21.1 + grow * 0.7 + (5.3 - grow * 1.7) * math.cos(k / 16 * math.pi / 2)) for k in range(17)]
            line = [(side * (1.3 + grow * 0.8), 21.1 + grow * 0.7), *curve, (side * (1.3 + grow * 0.8), 21.1 + grow * 0.7)]
            for (x0, z0), (x1, z1) in zip(line, line[1:]):
                if math.hypot(x1 - x0, z1 - z0) > 0.01:
                    bar = box((0, 0, 0), (math.hypot(x1 - x0, z1 - z0) + 0.2, 0.34, 0.26), look, 0.05)
                    bar.matrix_world = Matrix.Translation(((x0 + x1) / 2, -0.16, (z0 + z1) / 2)) @ Matrix.Rotation(-math.atan2(z1 - z0, x1 - x0), 4, "Y")
                    parts.append(bar)
        parts.append(box((side * 0.45, -0.18, 13), (0.5, 0.4, 26), gold, 0.08))
        bpy.context.view_layer.update()
        for part in parts:
            world = part.matrix_world.copy()
            part.parent = hinge
            part.matrix_world = Matrix.Translation((0, 2.6, base)) @ world
        doors.append(hinge)
    # 문 안쪽의 빛
    light = material("light", (1.0, 0.72, 0.36), glow=1)
    behind = mesh("behind", [(x * 1.5, 9.5, base + z * 1.5) for x, z in arch(8, 19)], [tuple(range(len(hole)))], light)
    behind.visible_shadow = False
    spill = bpy.data.objects.new("spill", bpy.data.lights.new("spill", "AREA"))
    scene.collection.objects.link(spill)
    spill.data.shape, spill.data.size, spill.data.size_y, spill.data.color = "RECTANGLE", 15, 24, (1.0, 0.66, 0.30)
    spill.data.spread = 2.2
    spill.matrix_world = Matrix.Translation((0, 8.5, base + 13)) @ Matrix.Rotation(math.pi / 2, 4, "X") @ Matrix.Rotation(0, 4, "Z")
    # 사이프러스
    for i, (x, y) in enumerate(((-47, -20), (47, -20), (-49, -8), (49, -8), (-49, 6), (49, 6), (-55, 20), (55, 20), (-42, -32), (42, -32), (-62, -30), (63, -26), (-70, 0), (70, 4))):
        tall_ = 15 + (i * 37 % 7)
        outline = [(max(0.05, 2.1 * math.sin(math.pi * min(1, t * 0.93 + 0.07)) ** 0.7 * (1 - t * 0.35)), t * tall_) for t in [k / 26 for k in range(27)]]
        crown = lathe((x, y, land(x, y) + 0.2), outline, tree_, 28)
        for point in crown.data.vertices:
            push = noise.fractal(point.co * 0.9, 0.8, 2, 4) * 0.55
            point.co.x += push * 0.9
            point.co.y += noise.fractal(point.co * 0.9 + Vector((9, 9, 9)), 0.8, 2, 4) * 0.5
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    scene.collection.objects.link(sun)
    sun.data.color, sun.data.energy, sun.data.angle = (1.0, 0.60, 0.30), 9, 0.02
    return {"doors": doors, "light": light, "spill": spill, "sun": sun}


def aim(scene, cam: dict) -> None:
    right, up, fwd, eye = (Vector(cam[k]) for k in ("right", "up", "fwd", "eye"))
    scene.camera.matrix_world = Matrix(((right.x, up.x, -fwd.x, eye.x), (right.y, up.y, -fwd.y, eye.y), (right.z, up.z, -fwd.z, eye.z), (0, 0, 0, 1)))
    scene.camera.data.sensor_width, scene.camera.data.lens = 36, 18 / cam["tan"]


def shoot(scene) -> np.ndarray:
    """한 장을 렌더링해 (높이, 너비, 5) 배열로 돌려준다: 투명도를 곱한 RGB, 투명도, 거리."""
    still = scene.render.image_settings
    still.media_type, still.file_format = "MULTI_LAYER_IMAGE", "OPEN_EXR_MULTILAYER"
    still.color_depth, still.exr_codec, still.use_exr_interleave = "32", "NONE", True
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = f"{folder}/frame.exr"
        bpy.ops.render.render(write_still=True)
        raw = Path(scene.render.filepath).read_bytes()
    return read_exr(raw)


def read_exr(raw: bytes) -> np.ndarray:
    at, names, box_ = 8, [], (0, 0, 0, 0)
    while raw[at]:
        end = raw.index(0, at)
        name, at = raw[at:end], raw.index(0, end + 1) + 1
        size = int.from_bytes(raw[at : at + 4], "little")
        value, at = raw[at + 4 : at + 4 + size], at + 4 + size
        if name == b"channels":
            spot = 0
            while value[spot]:
                end = value.index(0, spot)
                names.append(value[spot:end].decode())
                spot = end + 17
        elif name == b"dataWindow":
            box_ = struct.unpack("<4i", value)
    wide, high = box_[2] - box_[0] + 1, box_[3] - box_[1] + 1
    start = at + 1 + high * 8
    lines = np.frombuffer(raw, "u1", offset=start).reshape(high, 8 + len(names) * wide * 4)[:, 8:]
    planes = np.ascontiguousarray(lines).view("<f4").reshape(high, len(names), wide)
    want = [next(i for i, each in enumerate(names) if each.endswith(tail)) for tail in ("Combined.R", "Combined.G", "Combined.B", "Combined.A", "Depth.Z")]
    return planes[:, want].transpose(0, 2, 1).astype("f4")


def build_terrace() -> None:
    """문 너머의 테라스. 양옆의 기둥만 화면에 걸치고 가운데는 이름을 위해 비워 둔다."""
    stone = material("pale", (0.80, 0.73, 0.64), rough=0.42, bump=0.22, scale=3.0, dirt=0.25)
    gold = material("gold", (1.0, 0.62, 0.22), metal=1, rough=0.22, bump=0.05, scale=1.4)
    for side in (-1, 1):
        for y, x in ((0, 13.4), (10, 15.0), (22, 17.2)):
            column(side * x, y, -9, 22, 1.05, stone, gold)
        box((side * 15.4, 11, 13.8), (7.4, 32, 1.6), stone)
        box((side * 15.4, 11, 14.9), (8.0, 32.6, 0.6), gold)


def build_trophy() -> bpy.types.Object:
    """네 잎이 받치는 컵에서 새싹이 자라는 트로피. 90도마다 같은 모양이라 4초마다 이어진다."""
    gold = material("gold", (1.0, 0.60, 0.19), metal=1, rough=0.13)
    satin = material("satin", (1.0, 0.56, 0.17), metal=1, rough=0.33, bump=0.12, scale=9)
    dark = material("dark", (0.012, 0.016, 0.035), rough=0.09, dirt=0.4, scale=6)
    axis = bpy.data.objects.new("axis", None)
    bpy.context.scene.collection.objects.link(axis)
    parts = [
        lathe((0, 0, 0), [(0.0, 0), (1.02, 0), (1.05, 0.04), (1.05, 0.30), (1.0, 0.36), (0.0, 0.36)], dark, 128),
        lathe((0, 0, 0.36), [(0.0, 0), (0.86, 0), (0.88, 0.03), (0.88, 0.08), (0.80, 0.12), (0.70, 0.13), (0.50, 0.20), (0.30, 0.36), (0.20, 0.58), (0.17, 0.72), (0.27, 0.78), (0.31, 0.85), (0.27, 0.92), (0.17, 0.98), (0.19, 1.06), (0.36, 1.14)], gold, 128),
        lathe((0, 0, 1.5), [(0.0, -0.02), (0.36, 0.0), (0.60, 0.12), (0.80, 0.34), (0.92, 0.66), (0.98, 1.02), (1.04, 1.34), (1.12, 1.50), (1.16, 1.52), (1.15, 1.56), (1.09, 1.55), (1.0, 1.36), (0.93, 1.0), (0.0, 0.96)], gold, 160),
        lathe((0, 0, 1.5), [(0.945, 0.70), (0.995, 0.73), (1.005, 0.80), (0.985, 0.85)], satin, 160),
    ]
    for k in range(4):
        quarter = Matrix.Rotation(k * math.pi / 2, 4, "Z")
        # 컵을 감싸 오르는 손잡이: 받침에서 나와 바깥으로 휘었다가 컵의 입 아래에 붙는다.
        path = [(0.05, 1.47), (0.34, 1.45), (0.66, 1.46), (1.04, 1.64), (1.37, 1.98), (1.50, 2.42), (1.44, 2.80), (1.24, 2.90), (0.99, 2.76)]
        rail = bpy.data.curves.new("handle", "CURVE")
        rail.dimensions, rail.bevel_depth, rail.bevel_resolution, rail.resolution_u = "3D", 0.055, 6, 16
        line = rail.splines.new("NURBS")
        line.points.add(len(path) - 1)
        line.use_endpoint_u, line.order_u = True, 4
        for point, (x, z) in zip(line.points, path):
            point.co, point.radius = (x, 0, z, 1), 1.0
        rail.materials.append(gold)
        handle = bpy.data.objects.new("handle", rail)
        bpy.context.scene.collection.objects.link(handle)
        handle.matrix_world = quarter
        blade = leaf((0, 0, 0), 1.24, 1, satin, 0.62)
        blade.matrix_world = quarter @ Matrix.Translation((0.08, 0, 2.94))
        parts += [handle, blade]
    parts.append(lathe((0, 0, 2.5), [(0.0, 0.95), (0.13, 0.90), (0.18, 0.78), (0.13, 0.66), (0.09, 0.5), (0.09, 0.0)], gold, 64))
    bpy.context.view_layer.update()
    for part in parts:
        world = part.matrix_world.copy()
        part.parent = axis
        part.matrix_world = world
    base = material("marble", (0.74, 0.69, 0.62), rough=0.25, bump=0.05, scale=5, dirt=0.3)
    ring = material("ring", (1.0, 0.62, 0.22), metal=1, rough=0.25)
    lathe((0, 0, -4), [(1.36, 0), (1.36, 3.74), (1.42, 3.80), (1.42, 3.94), (1.36, 4.0), (0.0, 4.0)], base, 128)
    lathe((0, 0, -4), [(1.38, 3.50), (1.425, 3.53), (1.425, 3.62), (1.38, 3.65)], ring, 128)
    for at, size, power, color in (((-5, -5, 5), 3.0, 900, (1.0, 0.80, 0.55)), ((5.5, -3, 3), 2.0, 420, (0.55, 0.68, 1.0)), ((3.5, 5, 6), 3.0, 1500, (1.0, 0.62, 0.30)), ((-4, 5, 4), 3.0, 900, (1.0, 0.66, 0.36))):
        lamp = bpy.data.objects.new("lamp", bpy.data.lights.new("lamp", "AREA"))
        bpy.context.scene.collection.objects.link(lamp)
        lamp.data.size, lamp.data.energy, lamp.data.color = size, power * 0.35, color
        lamp.matrix_world = Matrix.Translation(at) @ (Vector((0, 0, 2)) - Vector(at)).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    return axis
