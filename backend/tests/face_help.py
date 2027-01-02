"""가상 카메라: 고개를 돌리는 가상 인물의 장면."""

import io
from typing import Any

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageFilter

from app import capture
from app.deps import today
from app.faces import EmbeddingCipher, unit
from demo.faces import HAIR, DemoEngine, draw_person

ANGLES = {"front": (0.0, 0.0), "left": (0.2, 0.0), "right": (-0.2, 0.0), "up": (0.0, -0.15), "down": (0.0, 0.15)}
ANGLES |= {f"{tall}_{wide}": (ANGLES[wide][0] * 0.7, ANGLES[tall][1] * 0.7) for tall in ("up", "down") for wide in ("left", "right")}
ROUND = ("front", "up", "up_left", "left", "down_left", "down", "down_right", "right", "up_right")
"""정면을 맞춘 뒤 한 바퀴."""


def scene(
    *people: int, pose: str = "front", radius: int = 150, at: tuple[int, int] | None = None, turn: float | None = None, blur: float = 0
) -> Image.Image:
    canvas = Image.new("RGB", (640, 640), (190, 230, 190))
    for slot, hair in enumerate(people):
        middle = at or (640 * (2 * slot + 1) // (2 * len(people)), 300)
        angle = ANGLES[pose] if turn is None else (turn, 0.0)
        draw_person(canvas, middle, radius, HAIR[hair], *angle)
    return canvas.filter(ImageFilter.GaussianBlur(blur)) if blur else canvas


def jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def frame(*people: int, **how: Any) -> bytes:
    return jpeg(scene(*people, **how))


def shot(pose: str, *parts: float) -> capture.Shot:
    return capture.Shot(pose, unit(np.array(parts)), ANGLES[pose][0])  # type: ignore[arg-type]


def register(client: TestClient, student_id: int, hair: int, poses: tuple[str, ...] = ("front",)) -> None:
    """촬영을 마친 것과 같은 상태로 만든다. 촬영 자체는 test_capture.py가 시험한다."""
    app = client.app
    assert isinstance(app, FastAPI)
    vector = np.zeros(len(HAIR))
    vector[hair] = 1
    cipher, limits = EmbeddingCipher(app.state.settings.face_key), app.state.church.faces
    with app.state.pool.connection() as conn:
        capture.save(conn, student_id, DemoEngine.name, cipher, [(pose, shot(pose, *vector)) for pose in poses]  # type: ignore[misc]
       , today(), limits)


def begin(client: TestClient, student_id: int) -> str:
    started = client.post(f"/api/students/{student_id}/face/captures")
    assert started.status_code == 201, started.text
    return f"/api/students/{student_id}/face/captures/{started.json()['id']}"


def send(client: TestClient, path: str, photo: bytes, side: str = "front") -> dict[str, Any]:
    answer = client.post(f"{path}/frames", files={"photo": ("frame.jpg", photo, "image/jpeg")}, data={"side": side})
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def film(client: TestClient, path: str, hair: int, sides: tuple[str, ...] = ROUND) -> dict[str, Any]:
    """방향마다 필요한 만큼 보낸다."""
    seen: dict[str, Any] = {}
    for side in sides:
        for _ in range(capture.NEED[side]):  # type: ignore[index]
            seen = send(client, path, frame(hair, pose=side), side)
    return seen


def identify(client: TestClient, *photos: bytes) -> dict[str, Any]:
    answer = client.post("/api/tablet/identify", files=[("photos", ("frame.jpg", photo, "image/jpeg")) for photo in photos])
    assert answer.status_code == 200, answer.text
    return dict(answer.json())
