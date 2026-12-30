"""'영화' 시상식 영상 네 편을 만든다.

PYTHONPATH=<bpy가 있는 곳> python3.13 movie.py <작업 폴더> [--small] [open stage trophy end]
중단해도 다시 실행하면 남은 장면부터 이어서 만든다. --small은 구도를 빨리 보는 작은 그림이다.
"""

import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).parent
FPS = 24
SMALL = "--small" in sys.argv
WORK = Path(sys.argv[1])
W, H = (640, 360) if SMALL else (1600, 900)
SAMPLES = 8 if SMALL else 16
FRAMES = {"open": 216, "stage": 192, "trophy": 192, "end": 120}
SUNS = {"open": (0.20, 1, 0.105), "end": (0.20, 1, 0.105), "stage": (-0.05, 1, 0.012), "trophy": (-0.05, 1, 0.012)}


def ease(a: float, b: float, v: float) -> float:
    v = min(1.0, max(0.0, (v - a) / (b - a)))
    return v * v * v * (v * (v * 6 - 15) + 10)


def camera(eye, at, tan: float = 0.62, door: float = 0.0) -> dict:
    eye, at = np.array(eye, float), np.array(at, float)
    fwd = (at - eye) / np.linalg.norm(at - eye)
    right = np.cross(fwd, [0, 0, 1])
    right /= np.linalg.norm(right)
    return {"eye": eye, "right": right, "up": np.cross(right, fwd), "fwd": fwd, "tan": tan, "door": door}


def shot(name: str, frame: int) -> dict:
    t = frame / FPS
    if name == "open":  # 구름 위를 날아 언덕의 문 앞에 선다. 문이 열리고 빛이 쏟아진다.
        u = t / 9
        go = 1 - (1 - u) ** 1.75 * (1 - 0.12 * u)
        far = 560 * (60 / 560) ** go
        angle = math.radians(-24) * (1 - go) ** 1.3
        high = 12 + 30 * (1 - ease(0, 0.62, u)) + 5 * math.sin(math.pi * u) ** 2
        look = 30 + 1.5 * ease(0.35, 0.95, u) - 14 * (1 - ease(0, 0.6, u))
        return camera((far * math.sin(angle), -far * math.cos(angle), high), (-26 * (1 - go) ** 2, 0, look), 0.62, math.radians(80) * ease(4.2, 8.5, t))
    if name == "end":  # 열린 문에서 물러나며 하늘 높이 오른다.
        go = 1 - (1 - t / 5) ** 2.2
        far = 96 * (330 / 96) ** go
        angle = math.radians(7) * go
        return camera((far * math.sin(angle), -far * math.cos(angle), 13 + 50 * go), (0, 0, 40 + 42 * go), 0.62, math.radians(80))
    return camera((0, -26, 2.2), (0, 30, 6.2), 0.60)


def differ(a: dict, b: dict) -> float:
    d1, d2 = (np.linalg.norm(c["eye"] - [0, 0, 24]) for c in (a, b))
    side = math.degrees(math.acos(min(1, float(np.dot(a["eye"][:2], b["eye"][:2]) / np.linalg.norm(a["eye"][:2]) / np.linalg.norm(b["eye"][:2])))))
    return abs(math.log(d1 / d2)) / 0.13 + side / 9 + math.degrees(abs(a["door"] - b["door"])) / 9


def keys(name: str) -> list[int]:
    """비싼 렌더링을 할 장면. 앞 장면과 충분히 달라졌을 때만 새로 그린다."""
    chosen = [0]
    for frame in range(1, FRAMES[name]):
        if differ(shot(name, chosen[-1]), shot(name, frame)) >= (1.6 if SMALL else 1) or frame == FRAMES[name] - 1:
            chosen.append(frame)
    return chosen


def line(cam: dict, *names: str) -> str:
    return " ".join(f"{v:.8f}" for name in names for v in np.atleast_1d(cam[name]))


class Tool:
    """C++ 도구와 표준 입출력으로 이야기한다."""

    def __init__(self, name: str) -> None:
        path = WORK / name
        source = HERE / f"{name}.cpp"
        if not path.exists() or path.stat().st_mtime < source.stat().st_mtime:
            subprocess.run(["g++", "-O3", "-march=native", "-ffast-math", "-fopenmp", str(source), "-o", str(path)], check=True)
        self.process = subprocess.Popen([str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(self, text: str) -> None:
        self.process.stdin.write(text + "\n")
        self.process.stdin.flush()
        if not self.process.stdout.readline():
            raise RuntimeError("도구가 멈췄습니다.")


def sky_line(name: str) -> str:
    x, y, z = SUNS[name]
    hill = 62 if name in ("open", "end") else 0
    light = 1.0 if hill else 0.55
    return f"gate - size {W} {H} part {1.6 if not SMALL else 1.25} sun {x} {y} {z} hill {hill} light {light}"


def around(tool: Tool, name: str) -> np.ndarray:
    path = WORK / f"around-{name}.raw"
    if not path.exists():
        eye = "0 -70 14" if name in ("open", "end") else "0 0 40"
        tool.ask(f"{sky_line(name)} size 1024 512 part 1 eye {eye} round 1 frame {path}")
        tool.ask(f"{sky_line(name)} round 0 eye 0 0 500 right 1 0 0 up 0 0 1 fwd 0 1 0 tan .5 size 32 18 frame {WORK / 'none.raw'}")
    return np.fromfile(path, "f4").reshape(512, 1024, 3)


def render_gate(name: str, env: np.ndarray) -> None:
    todo = [k for k in keys(name) if not (WORK / f"{name}-key{k:03}.raw").exists()]
    if not todo:
        return
    import gate
    from mathutils import Vector

    scene = gate.reset(SAMPLES, (W, H))
    gate.surroundings(scene, env, 1.15)
    made = gate.build_gate(scene)
    made["sun"].matrix_world = Vector(SUNS[name]).to_track_quat("Z", "Y").to_matrix().to_4x4()
    glow_ = next(n for n in made["light"].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for k in todo:
        cam = shot(name, k)
        gate.aim(scene, cam)
        for hinge, side in zip(made["doors"], (-1, 1)):
            hinge.rotation_euler = (0, 0, -side * cam["door"])
        share = math.sin(cam["door"]) if cam["door"] < math.pi / 2 else 1
        glow_.inputs["Emission Strength"].default_value = 3.2 if cam["door"] else 0.01
        made["spill"].data.energy = 26000 * share + 1
        gate.shoot(scene).tofile(WORK / f"part.raw")
        (WORK / "part.raw").rename(WORK / f"{name}-key{k:03}.raw")
        print(name, "key", k, flush=True)


def save(name: str, frame: int, image: np.ndarray) -> None:
    folder = WORK / name
    folder.mkdir(exist_ok=True)
    Image.fromarray(image).save(folder / "part.png", compress_level=1)
    (folder / "part.png").rename(folder / f"{frame:04}.png")


def left(name: str) -> list[int]:
    return [f for f in range(FRAMES[name]) if not (WORK / name / f"{f:04}.png").exists()]


def spot_of(cam: dict, point) -> tuple[float, float]:
    q = np.array(point, float) - cam["eye"]
    z = max(1.0, float(q @ cam["fwd"]))
    return float(q @ cam["right"]) / z / cam["tan"] / 2 + 0.5, 0.5 - float(q @ cam["up"]) / z / cam["tan"] / 2 * W / H


def journey(name: str, sky: Tool) -> None:
    """문으로 다가가는 장면과 멀어지는 장면."""
    import finish

    render_gate(name, around(sky, name))
    warp, chosen = Tool("warp"), keys(name)
    warp.process.stdin.write(f"{W} {H}\n")
    fields = ("eye", "right", "up", "fwd", "tan", "door")
    for f in left(name):
        cam = shot(name, f)
        after = next(k for k in chosen if k >= f)
        before = max(k for k in chosen if k <= f)
        pair = [before] if before == after else [before, after]
        gate_file = WORK / "gate.raw"
        warp.ask(f"{len(pair)} {line(cam, *fields)} {(f - before) / max(1, after - before)} " + " ".join(f"{line(shot(name, k), *fields)} {WORK}/{name}-key{k:03}.raw" for k in pair) + f" {gate_file}")
        lamp = 0.35
        if name == "open":
            lamp = 0.35 * ease(4.6, 8.0, f / FPS)
        sky.ask(f"{sky_line(name)} lamp {lamp} eye {line(cam, 'eye')} right {line(cam, 'right')} up {line(cam, 'up')} fwd {line(cam, 'fwd')} tan {cam['tan']} gate {gate_file} frame {WORK / 'frame.raw'}")
        image = np.fromfile(WORK / "frame.raw", "f4").reshape(H, W, 3)
        t, seconds = f / FPS, FRAMES[name] / FPS
        opened = ease(4.4, 8.2, t) if name == "open" else 1.0
        flood = ease(7.8, 9.0, t) if name == "open" else 0.0
        door = spot_of(cam, (0, -3, 24))
        sun = spot_of(cam, np.array(SUNS[name]) * 5000)
        source = door if opened > 0.02 else sun
        image = finish.glow(image, center=source, shafts=0.06 + 0.13 * opened, bloom=0.045 + 0.02 * opened + 0.25 * flood, start=1.5, reach=0.8, near=16.7 / float(np.linalg.norm(cam["eye"])) / 2 / cam["tan"] if name == "end" else 0)
        extra = finish.drift((H, W), t / 8, dust=150, leaves=0, seed=3) if name == "open" else finish.drift((H, W), t / 8, dust=150, leaves=74, seed=9, burst=t / seconds * 1.25)
        image = image * (1 - extra[..., 3:]) + extra[..., :3] * (0.8 if name == "open" else 1.0)
        save(name, f, finish.grade(image, 0.48 + 0.25 * flood, wash=0.96 * ease(8.2, 8.96, t) if name == "open" else 0.0))
        print(name, f, flush=True)


def loop(name: str, sky: Tool) -> None:
    """이름과 상 이름의 바탕. 8초가 끊김 없이 이어진다. 구름은 천천히 움직이므로 1초에 네 장만 그린다."""
    import finish

    cam, total, every = shot(name, 0), FRAMES[name], 6
    env = around(sky, name)
    still = WORK / "terrace.raw"
    if name == "stage" and not still.exists():
        import gate

        scene = gate.reset(SAMPLES * 4, (W, H))
        gate.surroundings(scene, env, 1.5)
        gate.build_terrace()
        gate.aim(scene, cam)
        gate.shoot(scene).tofile(still)
    blend = 48  # 끝의 2초를 처음 앞의 2초와 겹쳐서 잇는다.
    for f in range(-blend, total + 1, every):
        path = WORK / f"{name}-cloud{f + blend:03}.raw"
        if not path.exists():
            sky.ask(f"{sky_line(name)} range -150 -4 drift {4000 + f * 0.055} eye {line(cam, 'eye')} right {line(cam, 'right')} up {line(cam, 'up')} fwd {line(cam, 'fwd')} tan {cam['tan']} gate - frame {path}")
            print(name, "cloud", f, flush=True)

    def clouds(f: float) -> np.ndarray:
        low = int(f // every) * every
        a, b = (np.fromfile(WORK / f"{name}-cloud{min(k, total) + blend:03}.raw", "f4").reshape(H, W, 3) for k in (low, low + every))
        return a + (b - a) * ((f - low) / every)

    if name == "trophy":
        spin_trophy(env)
    front = np.fromfile(still, "f4").reshape(H, W, 5)[..., :4] if name == "stage" else None
    for f in left(name):
        phase = f / total
        image = clouds(f)
        if f >= total - blend:
            image = image + (clouds(f - total) - image) * ease(total - blend, total, f)
        if front is None:
            from scipy import ndimage

            image = ndimage.gaussian_filter(image, (W / 260, W / 260, 0))  # 초점은 트로피에 맞춘다.
            cup = np.fromfile(WORK / f"trophy-key{f % 96:03}.raw", "f4").reshape(H, W, 4)
        else:
            cup = front
        image = image * (1 - cup[..., 3:]) + cup[..., :3]
        sun = spot_of(cam, np.array(SUNS[name]) * 5000)
        image = finish.glow(image, center=sun, shafts=0.05, bloom=0.045, start=1.5)
        image += beams((H, W), phase, sun)
        extra = finish.drift((H, W), phase, dust=230, leaves=30 if name == "stage" else 16, seed=5 if name == "stage" else 8)
        image = image * (1 - extra[..., 3:]) + extra[..., :3]
        save(name, f, finish.grade(image, 0.56, vignette=0.45))
        print(name, f, flush=True)


def beams(shape: tuple[int, int], phase: float, center: tuple[float, float]) -> np.ndarray:
    """위에서 내려오는 넓은 빛기둥. 천천히 흔들리고 처음으로 돌아온다."""
    h, w = shape
    ys, xs = np.mgrid[0 : h : 4, 0 : w : 4]
    angle = np.arctan2(xs / w - 0.42, ys / h + 0.55)
    light = np.zeros(ys.shape, "f4")
    for n, (at, wide, power) in enumerate(((-0.34, 0.050, 0.8), (-0.12, 0.034, 0.6), (0.06, 0.060, 0.9), (0.27, 0.040, 0.7), (0.46, 0.055, 0.6))):
        middle = at + 0.035 * math.sin(math.tau * (phase + n * 0.23))
        light += power * (0.75 + 0.25 * math.sin(math.tau * (phase * (1 + n % 2) + n * 0.37))) * np.exp(-(((angle - middle) / wide) ** 2))
    light *= np.clip(1.05 - ys / h, 0, 1) ** 1.4 * 0.055
    import finish

    return finish.large(light[..., None] * np.array([1.0, 0.70, 0.38], "f4"), shape)


def spin_trophy(env: np.ndarray) -> None:
    todo = [f for f in range(96) if not (WORK / f"trophy-key{f:03}.raw").exists()]
    if not todo:
        return
    import gate

    scene = gate.reset(8 if SMALL else 12, (W, H))
    gate.surroundings(scene, env, 1.6)
    axis = gate.build_trophy()
    gate.aim(scene, camera((0, -14.6, 1.95), (0, 0, 1.08), 0.42))
    still = scene.render
    still.use_border = True
    still.border_min_x, still.border_max_x, still.border_min_y, still.border_max_y = 0.30, 0.70, 0.0, 1.0
    for f in todo:
        axis.rotation_euler = (0, 0, f / 96 * math.pi / 2)
        gate.shoot(scene)[..., :4].tofile(WORK / "part.raw")
        (WORK / "part.raw").rename(WORK / f"trophy-key{f:03}.raw")
        print("trophy key", f, flush=True)


if __name__ == "__main__":
    WORK.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(HERE))
    sky_tool = Tool("sky")
    for each in [name for name in sys.argv[2:] if name in FRAMES] or list(FRAMES):
        (journey if each in ("open", "end") else loop)(each, sky_tool)
