"""로고와 배경 사진. 촬영 정보를 뺀 사본만 데이터베이스에 저장한다."""

import hashlib
import io
from typing import Literal

import numpy as np
from PIL import Image as Pil

from app.db import Conn
from app.images import decode

Kind = Literal["logo", "background"]
MAX_PX: dict[Kind, int] = {"logo": 512, "background": 2048}


def add(conn: Conn, data: bytes, kind: Kind) -> str:
    """저장한 사진의 번호. 같은 사진을 다시 올리면 같은 번호가 된다."""
    image = decode(data, "RGBA" if kind == "logo" else "RGB")
    image.thumbnail((MAX_PX[kind], MAX_PX[kind]))
    # 화소만 옮겨 담아 촬영 위치와 시각 같은 정보를 남기지 않는다.
    clean = Pil.frombytes(image.mode, image.size, image.tobytes())
    out = io.BytesIO()
    clean.save(out, "PNG" if kind == "logo" else "JPEG", quality=85)
    return put_back(conn, out.getvalue(), kind)


def put_back(conn: Conn, body: bytes, kind: Kind) -> str:
    """이미 정리한 사본을 그대로 저장한다. 설정 묶음에서 가져올 때도 쓴다."""
    media_type, shade = "image/png" if kind == "logo" else "image/jpeg", _shade(decode(body))
    picture = hashlib.sha256(body).hexdigest()[:32]
    conn.execute(
        "insert into church_pictures (id, media_type, body, shade) values (%s, %s, %s, %s) on conflict do nothing",
        (picture, media_type, body, shade),
    )
    return picture


def _shade(image: Pil.Image) -> float:
    """사진을 32칸으로 줄였을 때 가장 어두운 칸의 밝기."""
    small = image.convert("L").resize((32, 32), Pil.Resampling.BOX)
    return float(np.asarray(small).min()) / 255
