"""얼굴 검출과 학생 매칭. 이미지는 맥미니 밖으로 나가지 않는다."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np
from cryptography.fernet import Fernet
from numpy.typing import NDArray

from app.config import FaceThresholds, Settings

Embedding = NDArray[np.float32]
Image = NDArray[np.uint8]
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Face:
    box: Box
    """사진 크기에 대한 비율 (왼쪽, 위, 너비, 높이)."""
    embedding: Embedding


class FaceEngine(Protocol):
    name: str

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


class OpenCvEngine:
    """YuNet으로 검출하고 SFace로 식별한다. 두 모델 모두 다른 교회 배포가 가능한 라이선스."""

    name = "yunet-sface"
    DETECTOR = "face_detection_yunet_2023mar.onnx"
    RECOGNIZER = "face_recognition_sface_2021dec.onnx"

    def __init__(self, model_dir: Path) -> None:
        paths = [model_dir / self.DETECTOR, model_dir / self.RECOGNIZER]
        for path in paths:
            if not path.exists():
                raise FileNotFoundError(f"얼굴 모델 파일이 없습니다: {path}")
        self._detector = cv2.FaceDetectorYN.create(str(paths[0]), "", (320, 320), 0.8)
        self._recognizer = cv2.FaceRecognizerSF.create(str(paths[1]), "")

    def find(self, rgb: Image) -> list[Face]:
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        height, width = bgr.shape[:2]
        self._detector.setInputSize((width, height))
        _, rows = self._detector.detect(bgr)
        faces: list[Face] = []
        for row in rows if rows is not None else []:
            crop = self._recognizer.alignCrop(bgr, row)
            x, y, w, h = (float(v) for v in row[:4])
            box = (x / width, y / height, w / width, h / height)
            faces.append(Face(box, unit(self._recognizer.feature(crop))))
        return faces


def open_engine(settings: Settings) -> FaceEngine | None:
    if settings.face_engine == "opencv":
        return OpenCvEngine(settings.model_dir)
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
