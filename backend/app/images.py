import io
import os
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


def decode(data: bytes, mode: Literal["RGB", "RGBA"] = "RGB") -> Pil.Image:
    try:
        with Pil.open(io.BytesIO(data)) as raw:
            return ImageOps.exif_transpose(raw).convert(mode)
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
