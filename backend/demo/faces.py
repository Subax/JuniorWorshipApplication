"""가상 얼굴. 실제 사람의 사진 없이 전체 과정을 시험한다.

가상 학생마다 머리색이 다르다. 검출기는 정해진 머리색 영역을 얼굴로 본다.
"""

from collections.abc import Sequence

import cv2
import numpy as np
from PIL import Image as Pil
from PIL import ImageDraw

from app.faces import Box, Face, Image, unit

HAIR: list[tuple[int, int, int]] = [
    (200, 30, 30), (30, 60, 200), (150, 40, 180), (240, 130, 20), (20, 130, 130),
    (120, 70, 20), (230, 60, 150), (40, 40, 40),
]
SKIN = (255, 220, 185)


def draw_person(canvas: Pil.Image, center: tuple[int, int], radius: int, hair: Sequence[int]) -> None:
    pen = ImageDraw.Draw(canvas)
    x, y = center
    r = radius
    pen.rounded_rectangle((x - r, y + r, x + r, y + r * 3), r // 2, fill=(255, 250, 235))
    pen.ellipse((x - r, y - r, x + r, y + r), fill=tuple(hair))
    pen.ellipse((x - r * 7 // 10, y - r // 2, x + r * 7 // 10, y + r * 9 // 10), fill=SKIN)
    for side in (-1, 1):
        ex = x + side * r * 3 // 10
        pen.ellipse((ex - r // 10, y, ex + r // 10, y + r // 5), fill=(60, 40, 30))
    pen.arc((x - r // 3, y + r // 5, x + r // 3, y + r * 6 // 10), 20, 160, fill=(190, 70, 60), width=max(2, r // 14))


class DemoEngine:
    name = "demo"

    def find(self, rgb: Image) -> list[Face]:
        height, width = rgb.shape[:2]
        faces: list[Face] = []
        for index, hair in enumerate(HAIR):
            distance = np.abs(rgb.astype(np.int16) - np.array(hair, dtype=np.int16)).max(axis=2)
            mask = (distance < 18).astype(np.uint8)
            _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
            for x, y, w, h, area in stats[1:]:
                if area < 400:
                    continue
                box: Box = (float(x / width), float(y / height), float(w / width), float(w / height))
                identity = np.zeros(len(HAIR), dtype=np.float32)
                identity[index] = 1
                faces.append(Face(box, unit(identity)))
        return faces
