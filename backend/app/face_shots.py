"""카메라 영상의 한 순간이 얼굴 등록이나 인증에 쓸 만한지 판단한다.

새 모델 없이 검출기가 알려 준 다섯 점과 밝기, 흐림만 계산한다. 아래 기준값은 합성 그림과 공개된 성인 사진 한 장으로 정한
임시 값이며, 실제 카메라와 아이 얼굴에서 확인이 필요하다.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import fmean
from typing import Literal

import cv2
import numpy as np

from app.config import FaceThresholds
from app.faces import Embedding, FaceEngine, Image, Points, Roster, Spot, align

Pose = Literal["front", "left", "right", "up", "down"]
"""왼쪽과 오른쪽은 아이 기준."""
Trouble = Literal[
    "nobody", "many", "closer", "back", "center", "tilt", "dark", "backlit", "bright", "moving", "turned", "covered"
]
"""이 순간을 쓰지 못하는 까닭. 안내 문구는 화면이 정한다."""

CLOSE, TOO_CLOSE = 0.24, 0.72
"""등록할 때 화면 너비에서 얼굴이 차지해야 하는 비율."""
FRAMED, MIDDLE = 0.30, 0.15
"""촬영을 시작할 때 얼굴이 차지해야 하는 비율과, 가운데에서 벗어나도 되는 정도. 버튼 없이 시작하므로 촬영 중보다 엄격하다."""
TILT = 25.0
DARK, BACKLIT, BACKLIGHT, BRIGHT = 55.0, 95.0, 70.0, 0.25
"""얼굴의 평균 밝기, 역광으로 볼 때의 얼굴 밝기, 배경과의 차이, 하얗게 날아간 부분의 비율."""
SHARP = 0.012
"""이보다 작으면 흐린 사진이다."""
STEADY = 0.5
"""방금까지 가장 또렷했던 순간과 견준 비율. 카메라마다 또렷한 정도가 달라 함께 본다."""
FACING, TURN, TOO_FAR = 0.10, 0.13, 0.45
"""코가 두 눈의 가운데에서 벗어난 비율: 정면, 옆모습, 지나치게 돌린 모습."""
LEVEL, NOD, TOO_HIGH = 0.14, 0.07, 0.28
"""코의 높이가 정면일 때와 다른 정도: 정면으로 보는 범위, 위나 아래를 본 것, 지나친 것."""
EYE_DETAIL, MOUTH_DETAIL, EYE_LIGHT = 9.0, 5.0, 0.45
"""가려지지 않은 눈과 입 주변의 밝기 변화, 뺨과 견준 눈 주변의 밝기. 머리카락, 마스크, 색안경처럼 뚜렷한 것만 찾는다."""
AGREE = 3
"""태블릿에서 본인으로 확정할 때 필요한 장면의 수."""


@dataclass(frozen=True)
class Angle:
    turn: float
    """0이 정면. 아이의 왼쪽을 보면 커진다."""
    nod: float
    """눈에서 입까지 중 코의 높이. 0.5쯤이 정면이고 아래를 보면 커진다."""
    tilt: float
    """어깨 쪽으로 기울인 각도."""


@dataclass(frozen=True)
class Look:
    """한 순간의 얼굴."""

    angle: Angle
    light: float
    behind: float
    """얼굴 바깥의 밝기."""
    glare: float
    sharp: float
    covered: bool


def angle_of(points: Points) -> Angle:
    """다섯 점의 비율만 본다. 사진이나 화면처럼 납작한 것은 돌려도 비율이 거의 같아서 옆모습으로 보이지 않는다."""
    left, right, nose, *mouth = points
    across = right - left
    span = float(np.hypot(*across)) or 1.0
    along = across / span
    down = np.array([-along[1], along[0]])
    middle = (left + right) / 2
    height = float((np.mean(mouth, axis=0) - middle) @ down) or 1.0
    return Angle(
        turn=float((nose - middle) @ along) / span,
        nod=float((nose - middle) @ down) / height,
        tilt=float(np.degrees(np.arctan2(across[1], across[0]))),
    )


def look_at(rgb: Image, spot: Spot) -> Look:
    # 크기를 맞춘 얼굴에서 재므로 카메라와의 거리에 따라 값이 달라지지 않는다.
    face = cv2.cvtColor(align(rgb, spot.points), cv2.COLOR_RGB2GRAY)
    inner = face[30:104, 22:90]
    small = cv2.cvtColor(cv2.resize(rgb, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    x, y, w, h = (round(value * 64) for value in spot.box)
    around = np.ones((64, 64), dtype=bool)
    around[max(0, y) : y + h, max(0, x) : x + w] = False
    # 어두운 곳의 잡음을 또렷한 것으로 세지 않도록 조금 뭉갠 뒤에 잰다.
    edges = cv2.Laplacian(cv2.GaussianBlur(face, (3, 3), 0), cv2.CV_64F)
    eyes = [face[44:60, at : at + 20] for at in (28, 64)]
    cheeks = max(float(face[64:80, 24:88].mean()), 1.0)
    return Look(
        angle=angle_of(spot.points),
        light=float(inner.mean()),
        behind=float(small[around].mean()) if around.any() else 0.0,
        glare=float((inner >= 250).mean()),
        sharp=float(edges.var() / max(float(face.var()), 1.0)),
        covered=float(face[84:100, 38:74].std()) < MOUTH_DETAIL
        or any(float(eye.std()) < EYE_DETAIL or float(eye.mean()) < cheeks * EYE_LIGHT for eye in eyes),
    )


def trouble_with(look: Look, best_sharp: float) -> Trouble | None:
    """등록과 인증에 함께 쓰는 확인."""
    if look.light < DARK:
        return "dark"
    if look.light < BACKLIT and look.behind - look.light > BACKLIGHT:
        return "backlit"
    if look.glare > BRIGHT:
        return "bright"
    if look.sharp < max(SHARP, best_sharp * STEADY):
        return "moving"
    return None


def place_trouble(spots: Sequence[Spot], starting: bool = False) -> Trouble | None:
    """등록할 때는 한 명이 가운데에 알맞은 크기로 있어야 한다. 멀리 지나가는 사람은 세지 않는다.

    starting은 아직 한 장도 모으지 않은 때. 얼굴이 동그라미에 맞아야 촬영이 시작된다.
    """
    if not spots:
        return "nobody"
    widths = sorted((spot.box[2] for spot in spots), reverse=True)
    if len(widths) > 1 and widths[1] > widths[0] / 2:
        return "many"
    x, y, w, h = nearest(spots).box
    if w > TOO_CLOSE:
        return "back"
    if w < (FRAMED if starting else CLOSE):
        return "closer"
    across, down = (MIDDLE, MIDDLE) if starting else (0.25, 0.3)
    if abs(x + w / 2 - 0.5) >= across or abs(y + h / 2 - 0.5) >= down:
        return "center"
    return None


ALMOST = frozenset({"back", "center", "tilt", "moving", "turned"})
"""얼굴은 보이므로 자세나 위치만 고치면 되는 것."""


def fit_of(said: str, spots: Sequence[Spot]) -> float:
    """동그라미의 색. 0은 빨강(인식 불가), 0.5는 노랑(조금만 고치면 됨), 1은 초록. 멀리 있으면 가까워질수록 커진다."""
    if said in ("good", "next"):
        return 1.0
    if said == "closer":
        return 0.3 + 0.5 * min(nearest(spots).box[2] / FRAMED, 1.0)
    return 0.5 if said in ALMOST else 0.0


def nearest(spots: Sequence[Spot]) -> Spot:
    return max(spots, key=lambda spot: spot.box[2] * spot.box[3])


def pose_of(angle: Angle, level: float | None) -> Pose | Literal["turned"] | None:
    """level은 그 아이가 정면을 볼 때의 코 높이. 얼굴마다 달라서 정면을 먼저 찍고, 위와 아래는 그때와 견준다."""
    nod = angle.nod - (0.5 if level is None else level)
    if abs(angle.turn) > TOO_FAR or abs(nod) > TOO_HIGH:
        return "turned"
    if level is None:
        return "front" if abs(angle.turn) <= FACING and abs(nod) <= LEVEL else None
    if abs(angle.turn) >= TURN:
        return None if abs(nod) > LEVEL else "left" if angle.turn > 0 else "right"
    return None if abs(nod) < NOD else "down" if nod > 0 else "up"


def agree(vectors: Sequence[Embedding], roster: Roster, limits: FaceThresholds) -> int | None:
    """모든 장면에서 같은 아이가 가장 닮았고, 평균이 기준을 넘고, 두 번째 아이와 차이가 날 때만 그 아이로 확정한다."""
    if len(vectors) < AGREE or not roster:
        return None
    rows = [{who: max(float(vector @ known) for known in templates) for who, templates in roster.items()} for vector in vectors]
    mean = {who: fmean(row[who] for row in rows) for who in roster}
    first, *others = sorted(mean, key=lambda who: mean[who], reverse=True)
    if any(row[first] < limits.ask or max(row.values()) > row[first] for row in rows):
        return None
    runner_up = mean[others[0]] if others else -1.0
    return first if mean[first] >= limits.auto and mean[first] - runner_up >= limits.margin else None


Seen = Literal["nobody", "far", "light", "moving", "turned", "stranger"]


def recognise(engine: FaceEngine, frames: Sequence[Image], roster: Roster, limits: FaceThresholds) -> int | Seen:
    """이어서 찍은 몇 장으로 누구인지 정한다. 정하지 못하면 아이에게 알려 줄 까닭을 돌려준다."""
    troubles: list[Seen] = []
    good: list[tuple[Image, Spot, Look]] = []
    for rgb in frames:
        spots = engine.spot(rgb)
        # 가장 가까운 얼굴만 본다. 뒤에 서 있는 친구로 인증되지 않아야 한다.
        if not spots or (spot := nearest(spots)).box[2] < limits.near:
            troubles.append("far" if spots else "nobody")
            continue
        look = look_at(rgb, spot)
        if abs(look.angle.turn) > TOO_FAR:
            troubles.append("turned")
        elif trouble := trouble_with(look, 0):
            troubles.append("moving" if trouble == "moving" else "light")
        else:
            good.append((rgb, spot, look))
    best = max((look.sharp for _, _, look in good), default=0.0)
    steady = [(rgb, spot) for rgb, spot, look in good if look.sharp >= best * STEADY]
    troubles += ["moving"] * (len(good) - len(steady))
    if len(steady) < AGREE:
        return Counter(troubles).most_common(1)[0][0] if troubles else "moving"
    return agree([engine.read(rgb, spot) for rgb, spot in steady], roster, limits) or "stranger"
