"""얼굴 검출과 학생 매칭. 이미지는 맥미니 밖으로 나가지 않는다."""

from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

import cv2
import numpy as np
from cryptography.fernet import Fernet
from numpy.typing import NDArray

from app.config import FaceThresholds, Settings

Embedding = NDArray[np.float32]
Image = NDArray[np.uint8]
Box = tuple[float, float, float, float]


Points = NDArray[np.float64]
"""두 눈, 코, 두 입꼬리의 위치 (5행 2열, 화소). 왼쪽과 오른쪽은 화면 기준."""


@dataclass(frozen=True)
class Spot:
    """얼굴이 있는 자리. 누구인지는 아직 계산하지 않았다."""

    box: Box
    """사진 크기에 대한 비율 (왼쪽, 위, 너비, 높이)."""
    points: Points


@dataclass(frozen=True)
class Face:
    box: Box
    embedding: Embedding


class FaceEngine(Protocol):
    name: str

    def spot(self, rgb: Image) -> list[Spot]:
        """얼굴의 자리만 찾는다. 특징값 계산보다 훨씬 빠르다."""

    def read(self, rgb: Image, spot: Spot) -> Embedding: ...

    def find(self, rgb: Image) -> list[Face]: ...


@dataclass(frozen=True)
class Match:
    student_id: int
    score: float
    box: Box


@dataclass(frozen=True)
class Matches:
    auto: list[Match]
    ask: list[Match]
    unknown: list[Box]


Roster = dict[int, list[Embedding]]


def unit(vector: NDArray[Any]) -> Embedding:
    flat = np.asarray(vector, dtype=np.float32).ravel()
    return np.asarray(flat / np.linalg.norm(flat), dtype=np.float32)


def match_faces(faces: list[Face], roster: Roster, limits: FaceThresholds) -> Matches:
    """한 사진에서 학생 한 명은 얼굴 하나에만, 얼굴 하나는 학생 한 명에만 연결한다."""
    scores = [
        {student: max(float(face.embedding @ known) for known in templates) for student, templates in roster.items()}
        for face in faces
    ]
    pairs = sorted(
        ((score, i, student) for i, row in enumerate(scores) for student, score in row.items() if score >= limits.ask),
        reverse=True,
    )
    auto: list[Match] = []
    ask: list[Match] = []
    used_faces: set[int] = set()
    used_students: set[int] = set()
    for score, i, student in pairs:
        if i in used_faces or student in used_students:
            continue
        used_faces.add(i)
        used_students.add(student)
        runner_up = max((s for other, s in scores[i].items() if other != student), default=-1.0)
        sure = score >= limits.auto and score - runner_up >= limits.margin
        (auto if sure else ask).append(Match(student, score, faces[i].box))
    return Matches(auto, ask, unknown=[face.box for i, face in enumerate(faces) if i not in used_faces])


# ArcFace 계열 모델이 학습한 112x112 얼굴에서 두 눈, 코, 입꼬리의 위치. 왼쪽과 오른쪽은 화면 기준.
_ARCFACE_POINTS = np.array(
    [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float64
)
_CROP = 112


def align(rgb: Image, points: NDArray[Any]) -> Image:
    """얼굴을 돌리고 줄여서 모델이 학습한 위치에 맞춘다 (최소제곱 닮음 변환)."""
    # 점을 복소수로 보면 닮음 변환은 '곱하기와 더하기'가 된다.
    source = points[:, 0] + 1j * points[:, 1]
    target = _ARCFACE_POINTS[:, 0] + 1j * _ARCFACE_POINTS[:, 1]
    centered = source - source.mean()
    turn = np.vdot(centered, target - target.mean()) / np.vdot(centered, centered).real
    move = target.mean() - turn * source.mean()
    matrix = np.array([[turn.real, -turn.imag, move.real], [turn.imag, turn.real, move.imag]])
    return np.asarray(cv2.warpAffine(rgb, matrix, (_CROP, _CROP)), dtype=np.uint8)


def join_scales(near: NDArray[Any], far: NDArray[Any]) -> NDArray[Any]:
    """줄인 사진에서 찾은 큰 얼굴(near)에, 원본에서만 보이는 작은 얼굴(far)을 더한다.

    원본에서 큰 얼굴은 일부만 잡히기도 하므로, 이미 찾은 얼굴과 겹치면 버린다.
    """

    def holds(box: NDArray[Any], other: NDArray[Any]) -> bool:
        x, y = other[0] + other[2] / 2, other[1] + other[3] / 2
        return bool(box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3])

    extra = [row for row in far if not any(holds(big, row) or holds(row, big) for big in near)]
    return np.vstack([near, *extra])


class AuraFaceEngine:
    """YuNet으로 검출하고 AuraFace로 식별한다. 두 모델 모두 다른 교회 배포가 가능한 라이선스."""

    name = "yunet-auraface"
    DETECTOR = "face_detection_yunet_2023mar.onnx"
    RECOGNIZER = "auraface_glintr100.onnx"
    CLOSE_UP_PX = 640
    """YuNet은 큰 얼굴을 놓치거나 일부만 잡는다. 큰 얼굴은 이 크기로 줄인 사진에서 찾는다."""

    def __init__(self, model_dir: Path) -> None:
        paths = [model_dir / self.DETECTOR, model_dir / self.RECOGNIZER]
        for path in paths:
            if not path.exists():
                raise FileNotFoundError(f"얼굴 모델 파일이 없습니다: {path}")
        self._detector = cv2.FaceDetectorYN.create(str(paths[0]), "", (320, 320), 0.8)
        self._recognizer = cv2.dnn.readNetFromONNX(str(paths[1]))
        # 태블릿 여러 대가 동시에 요청한다. 두 모델 모두 호출 사이에 상태를 가지므로 한 번에 하나씩 처리한다.
        self._lock = Lock()

    def find(self, rgb: Image) -> list[Face]:
        return [Face(spot.box, self.read(rgb, spot)) for spot in self.spot(rgb)]

    def spot(self, rgb: Image) -> list[Spot]:
        height, width = rgb.shape[:2]
        with self._lock:
            rows = self._detect(rgb)
            if max(height, width) > self.CLOSE_UP_PX:
                shrink = self.CLOSE_UP_PX / max(height, width)
                small = cv2.resize(rgb, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
                near = self._detect(np.asarray(small, dtype=np.uint8)) / shrink
                rows = join_scales(near, rows)
        size = np.array([width, height, width, height])
        return [Spot(_box(row[:4] / size), row[4:14].reshape(5, 2)) for row in rows]

    def read(self, rgb: Image, spot: Spot) -> Embedding:
        crop = align(rgb, spot.points)
        with self._lock:
            self._recognizer.setInput(cv2.dnn.blobFromImage(crop, 1 / 127.5, (_CROP, _CROP), (127.5, 127.5, 127.5)))
            return unit(self._recognizer.forward())

    def _detect(self, rgb: Image) -> NDArray[Any]:
        """한 줄에 얼굴 하나: 왼쪽, 위, 너비, 높이, 다섯 점의 좌표."""
        self._detector.setInputSize((rgb.shape[1], rgb.shape[0]))
        _, rows = self._detector.detect(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        return np.empty((0, 14)) if rows is None else np.asarray(rows[:, :14], dtype=np.float64)


def _box(row: NDArray[Any]) -> Box:
    x, y, w, h = (float(v) for v in row)
    return x, y, w, h


def open_engine(settings: Settings) -> FaceEngine | None:
    if settings.face_engine == "opencv":
        return AuraFaceEngine(settings.model_dir)
    if settings.face_engine == "demo":
        from demo.faces import DemoEngine

        return DemoEngine()
    return None


class EmbeddingCipher:
    def __init__(self, key: str) -> None:
        self._fernet = Fernet(key)

    def seal(self, embedding: Embedding) -> bytes:
        return self._fernet.encrypt(embedding.astype(np.float32).tobytes())

    def open(self, sealed: bytes) -> Embedding:
        return np.frombuffer(self._fernet.decrypt(sealed), dtype=np.float32)
