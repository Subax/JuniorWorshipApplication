"""가상 얼굴. 실제 사람의 사진 없이 전체 과정을 시험한다.

가상 학생마다 머리색이 다르다. 검출기는 정해진 머리색 영역을 얼굴로 본다.
"""

from collections.abc import Sequence

import cv2
import numpy as np
from PIL import Image as Pil
from PIL import ImageDraw

from app.faces import Box, Embedding, Face, Image, Points, Spot, unit

HAIR: list[tuple[int, int, int]] = [
    (200, 30, 30), (30, 60, 200), (150, 40, 180), (240, 130, 20), (20, 130, 130),
    (120, 70, 20), (230, 60, 150), (40, 40, 40),
]
SKIN, EYE, NOSE, MOUTH = (255, 220, 185), (70, 45, 30), (225, 160, 120), (190, 70, 60)


def draw_person(canvas: Pil.Image, center: tuple[int, int], radius: int, hair: Sequence[int], turn: float = 0, nod: float = 0) -> None:
    """turn은 아이의 왼쪽(화면의 오른쪽)으로, nod는 아래로 고개를 돌린 정도. face_shots.Angle의 값과 같은 크기로 나타난다."""
    pen = ImageDraw.Draw(canvas)
    x, y = center
    r = radius
    pen.rounded_rectangle((x - r, y + r, x + r, y + r * 3), r // 2, fill=(255, 250, 235))
    pen.ellipse((x - r, y - r, x + r, y + r), fill=tuple(hair))
    pen.ellipse((x - r * 7 // 10, y - r // 2, x + r * 7 // 10, y + r * 9 // 10), fill=SKIN)
    x, y = x + round(turn * r * 0.3), y + round(nod * r * 0.3)
    for side in (-1, 1):
        ex = x + side * r * 3 // 10
        pen.ellipse((ex - r // 10, y, ex + r // 10, y + r // 5), fill=EYE)
    pen.arc((x - r // 3, y + r // 5, x + r // 3, y + r * 6 // 10), 20, 160, fill=MOUTH, width=max(2, r // 14))
    # 눈 사이는 0.6r, 눈에서 입꼬리까지는 0.37r이다. 코는 눈과 입보다 앞에 있어 더 많이 움직인다.
    nx, ny, size = x + round(turn * r * 0.6), y + round(r * 0.285 + nod * r * 0.37), max(2, r // 14)
    pen.ellipse((nx - size, ny - size, nx + size, ny + size), fill=NOSE)


class DemoEngine:
    name = "demo"

    def find(self, rgb: Image) -> list[Face]:
        return [Face(spot.box, self.read(rgb, spot)) for spot in self.spot(rgb)]

    def spot(self, rgb: Image) -> list[Spot]:
        height, width = rgb.shape[:2]
        spots: list[Spot] = []
        for hair in HAIR:
            _, _, stats, _ = cv2.connectedComponentsWithStats(_near(rgb, hair, 17))
            for x, y, w, h, area in stats[1:]:
                if area < 400:
                    continue
                box: Box = (float(x / width), float(y / height), float(w / width), float(h / height))
                spots.append(Spot(box, _points(rgb, int(x), int(y), int(w), int(h))))
        return spots

    def read(self, rgb: Image, spot: Spot) -> Embedding:
        """정수리의 색이 곧 그 사람이다."""
        x, y, w, h = spot.box
        top = rgb[int((y + h * 0.1) * rgb.shape[0]), int((x + w / 2) * rgb.shape[1])].astype(np.int16)
        identity = np.zeros(len(HAIR), dtype=np.float32)
        identity[min(range(len(HAIR)), key=lambda index: int(np.abs(top - np.array(HAIR[index])).max()))] = 1
        return unit(identity)


def _near(rgb: Image, color: Sequence[int], within: int) -> Image:
    middle = np.array(color)
    return np.asarray(cv2.inRange(rgb, np.clip(middle - within, 0, 255), np.clip(middle + within, 0, 255)) > 0, dtype=np.uint8)


def _points(rgb: Image, x: int, y: int, w: int, h: int) -> Points:
    """그림의 눈, 코, 입. 너무 작아서 보이지 않으면 정면으로 본다."""
    cx, cy, r = x + w / 2, y + h / 2, w / 2
    # 머리카락과 얼굴의 경계에는 입과 비슷한 색이 생기므로 얼굴 안쪽만 본다.
    left, top = max(0, round(cx - 0.45 * r)), max(0, round(cy - 0.15 * r))
    inside = rgb[top : round(cy + 0.68 * r), left : round(cx + 0.45 * r)]
    eyes, nose, mouth = (np.argwhere(_near(inside, color, 28)) for color in (EYE, NOSE, MOUTH))
    if min(len(eyes), len(nose), len(mouth)) < 4:
        return np.array([[cx - 0.3 * r, cy + 0.1 * r], [cx + 0.3 * r, cy + 0.1 * r], [cx, cy + 0.285 * r],
                         [cx - 0.31 * r, cy + 0.47 * r], [cx + 0.31 * r, cy + 0.47 * r]])  # fmt: skip
    halves = eyes[:, 1] < eyes[:, 1].mean()
    ends = [mouth[mouth[:, 1].argmin()], mouth[mouth[:, 1].argmax()]]
    found = np.array([eyes[halves].mean(axis=0), eyes[~halves].mean(axis=0), nose.mean(axis=0), *ends])
    return np.asarray(found[:, ::-1] + (left, top), dtype=np.float64)
