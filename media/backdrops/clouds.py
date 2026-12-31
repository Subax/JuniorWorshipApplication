"""뭉게구름. 공을 겹겹이 붙여 만든 입체에 햇빛을 통과시켜 밝기를 계산한다."""
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates, shift, zoom


def noise(shape: tuple[int, int, int], cell: float, octaves: int, rng: np.random.Generator) -> np.ndarray:
    """평균 0, 폭이 약 1인 부드러운 무늬."""
    out = np.zeros(shape, np.float32)
    for k in range(octaves):
        size = cell / 2**k
        lattice = rng.normal(size=[int(n / size) + 4 for n in shape]).astype(np.float32)
        out += zoom(lattice, [n / (m - 3) for n, m in zip(shape, lattice.shape)], order=1)[: shape[0], : shape[1], : shape[2]] * 0.5**k
    return out


def balls(rng: np.random.Generator, width: float, height: float, lean: float) -> np.ndarray:
    """(x, 깊이, 높이, 반지름). 아래는 평평하고 위로 갈수록 작은 덩이가 돋는다. 가로 1 기준."""
    out = []
    first = []
    for x in np.linspace(-0.5, 0.5, 11):
        crest = height * np.exp(-(((x - lean) / 0.26) ** 2)) + 0.045
        n = max(1, round(crest / 0.06))
        for k in range(n):
            r = (0.05 + 0.035 * rng.random()) * width * (1.15 - 0.4 * k / n)
            first.append((x * width * 0.86 + rng.normal(0, 0.02), rng.normal(0, 0.05), 0.03 + crest * (k + 0.5) / n, r))
    parents = np.array(first)
    out.append(parents)
    for count, scale in ((9, 0.5), (8, 0.48), (6, 0.5)):
        way = rng.normal(size=(len(parents), count, 3))
        way[..., 2] = np.abs(way[..., 2]) * 1.1 - 0.35
        way /= np.linalg.norm(way, axis=2, keepdims=True)
        r = parents[:, None, 3] * scale * rng.uniform(0.65, 1.25, (len(parents), count))
        at = parents[:, None, :3] + way * parents[:, None, 3:4] * 0.88
        parents = np.concatenate([at, r[..., None]], 2).reshape(-1, 4)
        parents = parents[parents[:, 2] > 0.005]
        out.append(parents)
    return np.concatenate(out)


def cumulus(seed: int, nx: int, tall: float, lean: float = 0.0, sun: tuple[float, float, float] = (-0.62, 0.42, 0.66)) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """가로 nx칸의 구름 하나. 햇빛(0~1), 하늘빛(0~1), 불투명도를 위가 0번 줄인 그림으로 돌려준다. sun은 해가 있는 쪽(오른쪽, 뒤, 위)."""
    rng = np.random.default_rng(seed)
    nz, ny = int(nx * (tall + 0.22)), int(nx * 0.3)
    step = 1.15 / nx
    near = np.full((nx, ny, nz), 0.03, np.float32)
    for x, y, z, r in balls(rng, 1.0, tall, lean):
        c = np.array([x / step + nx / 2, y / step + ny / 2, z / step + nz * 0.07])
        reach = r / step + 5
        lo, hi = np.maximum(np.floor(c - reach), 0).astype(int), np.minimum(np.ceil(c + reach) + 1, (nx, ny, nz)).astype(int)
        if (lo >= hi).any():
            continue
        gx, gy, gz = np.ogrid[lo[0] : hi[0], lo[1] : hi[1], lo[2] : hi[2]]
        d = np.sqrt((gx - c[0]) ** 2 + (gy - c[1]) ** 2 + ((gz - c[2]) * 1.08) ** 2) * step - r
        box = near[lo[0] : hi[0], lo[1] : hi[1], lo[2] : hi[2]]
        np.minimum(box, d.astype(np.float32), out=box)
    # 가장자리를 무늬로 헐어 솜처럼 만든다. 바닥은 옅고 평평하다.
    rough = noise((nx, ny, nz), nx / 14, 5, rng)
    up = (np.arange(nz) - nz * 0.07) * step
    rho = np.clip((-near + rough * 0.0085 - 0.002) / 0.012, 0, 1) * np.clip(up / 0.045 + 0.25 + rough * 0.25, 0, 1)
    rho = rho.astype(np.float32) * 95 * step
    # 해 쪽에서부터 빛이 지나온 두께
    s = np.array(sun) / np.linalg.norm(sun)
    order = range(nx) if s[0] < 0 else range(nx - 1, -1, -1)
    slope = (s[1] / -abs(s[0]), s[2] / -abs(s[0]))
    depth = np.zeros_like(rho)
    past = np.zeros((ny, nz), np.float32)
    for i in order:
        past = shift(past, slope, order=1, mode="constant") + rho[i] / abs(s[0])
        depth[i] = past
    lit = 0.50 * np.exp(-depth * 0.75) + 0.32 * np.exp(-depth * 0.16) + 0.18 * np.exp(-depth * 0.035)
    above = np.cumsum(rho[:, :, ::-1], 2)[:, :, ::-1]
    sky = 0.45 * np.exp(-above * 0.10) + 0.55 * np.clip(up / tall, 0, 1) ** 0.6
    through = np.exp(-(np.cumsum(rho, 1) - rho * 0.5))
    weight = through * (1 - np.exp(-rho))
    cover = weight.sum(1)
    flat = lambda v: ((v * weight).sum(1) / np.maximum(cover, 1e-4)).T[::-1]
    return flat(lit), flat(sky.astype(np.float32)), np.clip(cover, 0, 1).T[::-1]
