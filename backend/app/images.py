import io
import os
import threading
from pathlib import Path
from typing import Literal

import numpy as np
import pillow_heif
from PIL import Image as Pil
from PIL import ImageOps

from app.faces import Image

pillow_heif.register_heif_opener()
Pil.MAX_IMAGE_PIXELS = 60_000_000
"""이 두 배(1억 2천만 화소)를 넘는 사진은 열지 않는다. 용량은 작아도 펼치면 메모리를 다 쓰는 파일을 막는다."""

Size = Literal["view", "thumb"]


class UnreadableImage(Exception):
    pass


AT_ONCE = 2
_TURNS = threading.BoundedSemaphore(AT_ONCE)
"""큰 사진은 펼치는 동안 수백 MB를 쓴다. 여러 기기가 함께 보내도 몇 장씩만 연다."""


def decode(data: bytes, mode: Literal["RGB", "RGBA"] = "RGB", fit: int | None = None) -> Pil.Image:
    """fit을 주면 긴 변을 그 크기까지 줄인다. JPEG는 펼치면서 줄이므로 메모리를 훨씬 적게 쓴다."""
    try:
        with _TURNS, Pil.open(io.BytesIO(data)) as raw:
            if fit:
                raw.draft(None, (fit, fit))
            image = ImageOps.exif_transpose(raw).convert(mode)
            if fit:
                image.thumbnail((fit, fit))
            return image
    except (OSError, ValueError, SyntaxError, Pil.DecompressionBombError) as error:
        raise UnreadableImage from error


def pixels(image: Pil.Image) -> Image:
    return np.asarray(image, dtype=np.uint8)


class PhotoStore:
    """화면용 사본만 보관한다. 다시 저장하면서 촬영 위치 등 EXIF 정보는 제거된다."""

    def __init__(self, data_dir: Path, view_px: int, thumb_px: int) -> None:
        self._dir = data_dir / "photos"
        self._px: dict[Size, int] = {"view": view_px, "thumb": thumb_px}

    def path(self, photo_id: int, size: Size) -> Path:
        return self._dir / size / f"{photo_id}.jpg"

    def save(self, photo_id: int, image: Pil.Image) -> tuple[int, int]:
        for size in ("view", "thumb"):
            copy = image.copy()
            copy.thumbnail((self._px[size], self._px[size]))
            self._write(self.path(photo_id, size), copy)
        with Pil.open(self.path(photo_id, "view")) as saved:
            return saved.size

    def load(self, photo_id: int) -> Pil.Image:
        return decode(self.path(photo_id, "view").read_bytes())

    def _write(self, path: Path, image: Pil.Image) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        image.save(partial, "JPEG", quality=85)
        os.replace(partial, path)
