"""앱에 들어 있는 배경 그림. 대표 색을 무엇으로 정해도 그 위의 글자가 보여야 하고, 느린 인터넷에서도 빨리 떠야 한다."""

import colorsys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app import colors

BACKDROPS = Path(__file__).parents[2] / "frontend/public/backgrounds"
USUAL = ("dawn", "dawn-tall")
SEASONS = ("spring", "sea", "fall", "snow", "xmas", "camp")

MAINS = [
    "#" + "".join(f"{round(part * 255):02X}" for part in colorsys.hls_to_rgb(hue / 24, light, strength))
    for hue in range(24) for light in (0.4, 0.5, 0.6, 0.7, 0.8, 0.9) for strength in (0.25, 0.5, 0.75, 1)
]


@pytest.mark.parametrize("name", USUAL)
def test_text_is_readable_on_the_usual_backdrop_in_every_main_color(name: str) -> None:
    with Image.open(BACKDROPS / f"{name}.webp") as image:
        light = {pixel for _, pixel in image.convert("RGB").resize((60, 60), Image.Resampling.BOX).getcolors(3600) or []}
    themes = [theme for main in MAINS if (theme := colors.theme_for(main))]
    assert len(themes) > 400
    for theme in themes:
        main = np.array([int(theme.main[at : at + 2], 16) for at in (1, 3, 5)])
        # style.css의 mix-blend-mode: screen과 같은 식
        shown = 255 - (255 - np.array(list(light))) * (255 - main) / 255
        darkest = shown[np.argmin(shown @ [0.2126, 0.7152, 0.0722])]
        seen = "#" + "".join(f"{round(part):02X}" for part in darkest)
        assert colors.contrast(theme.ink, seen) >= colors.READABLE, theme.main


def test_backdrops_are_small_files() -> None:
    size = {name: (BACKDROPS / f"{name}.webp").stat().st_size for name in (*USUAL, *SEASONS)}
    assert sum(size[name] for name in USUAL) <= 600_000
    assert all(size[name] <= 300_000 for name in SEASONS), size
