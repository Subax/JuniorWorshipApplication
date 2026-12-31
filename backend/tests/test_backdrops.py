"""앱에 들어 있는 배경 그림. 대표 색을 무엇으로 정해도 그 위의 글자가 보여야 하고, 느린 인터넷에서도 빨리 떠야 한다."""

import colorsys
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app import colors

FRONTEND = Path(__file__).parents[2] / "frontend"
BACKDROPS = FRONTEND / "public/backgrounds"
STYLE = (FRONTEND / "src/style.css").read_text()
USUAL = ("dawn", "dawn-tall")
SEASONS = ("spring", "sea", "fall", "snow", "xmas", "camp")

MAINS = [
    "#" + "".join(f"{round(part * 255):02X}" for part in colorsys.hls_to_rgb(hue / 24, light, strength))
    for hue in range(24) for light in (0.4, 0.5, 0.6, 0.7, 0.8, 0.9) for strength in (0.25, 0.5, 0.75, 1)
] + ["#5BC55B", "#9E9E9E", "#BDBDBD"]
LUMA = np.array([0.3, 0.59, 0.11])


def rgb(color: str) -> np.ndarray:
    return np.array([int(color[at : at + 2], 16) for at in (1, 3, 5)]) / 255


def linear(value: np.ndarray) -> np.ndarray:
    return np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)


def brightness(value: np.ndarray) -> np.ndarray:
    return linear(value) @ [0.2126, 0.7152, 0.0722]


def tint_share(main: np.ndarray) -> float:
    """대표 색이 초록에서 떨어진 정도(0~1). style.css의 clamp(0, max(110 - h, h - 160) / 25, ...)와 같은 식. 회색은 색상이 0도이다."""
    cone = np.cbrt(linear(main) @ np.array([[0.4122214708, 0.2119034982, 0.0883024619], [0.5363325363, 0.6806995451, 0.2817188376], [0.0514459929, 0.1073969566, 0.6299787005]]))
    a, b = cone @ [1.9779984951, -2.4285922050, 0.4505937099], cone @ [0.0259040371, 0.7827717662, -0.8086757660]
    hue = np.degrees(np.arctan2(b, a)) % 360 if np.hypot(a, b) > 1e-4 else 0
    return float(np.clip(max(110 - hue, hue - 160) / 25, 0, 1))


def color_blend(below: np.ndarray, main: np.ndarray) -> np.ndarray:
    """mix-blend-mode: color. 그림의 밝기는 두고 색상과 진하기만 main으로 바꾼다."""
    light = (below @ LUMA)[..., None]
    out = main + light - main @ LUMA
    least, most = out.min(-1, keepdims=True), out.max(-1, keepdims=True)
    out = np.where(least < 0, light + (out - light) * light / np.maximum(light - least, 1e-9), out)
    return np.where(most > 1, light + (out - light) * (1 - light) / np.maximum(most - light, 1e-9), out)


def cells(name: str, main: np.ndarray, picture: np.ndarray, field: np.ndarray) -> np.ndarray:
    """화면에 보이는 색을 글자 한 자쯤 되는 60x60칸으로 나눈 것."""
    lift = min(tint_share(main) * 0.12, 0.12)
    picture = picture * (1 - lift) + lift
    share = (field * min(tint_share(main), 0.75))[..., None]
    shown = picture * (1 - share) + color_blend(picture, main) * share
    high, wide = shown.shape[0] // 60, shown.shape[1] // 60
    return shown.reshape(60, high, 60, wide, 3).mean((1, 3)).reshape(-1, 3)


@pytest.fixture(scope="module", params=USUAL)
def scene(request: pytest.FixtureRequest) -> tuple[str, np.ndarray, np.ndarray]:
    name = request.param
    with Image.open(BACKDROPS / f"{name}.webp") as image, Image.open(BACKDROPS / f"{name}-field.webp") as field:
        size = (240, 240)
        picture = np.asarray(image.convert("RGB").resize(size, Image.Resampling.BOX)) / 255
        return name, picture, np.asarray(field.convert("RGBA").getchannel("A").resize(size, Image.Resampling.BOX)) / 255


THEMES = [theme for main in MAINS if (theme := colors.theme_for(main))]


def test_the_style_is_what_these_tests_assume() -> None:
    assert "oklch(from var(--color-main) l c h / clamp(0, max(110 - h, h - 160) / 25, 0.75))" in STYLE
    assert "oklch(from var(--color-main) 1 0 h / clamp(0, max(110 - h, h - 160) / 25 * 0.12, 0.12))" in STYLE
    assert "mix-blend-mode: color" in STYLE
    assert len(THEMES) > 400


def test_text_is_readable_on_the_usual_backdrop_in_every_main_color(scene: tuple[str, np.ndarray, np.ndarray]) -> None:
    for theme in THEMES:
        darkest = brightness(cells(scene[0], rgb(theme.main), *scene[1:])).min()
        assert (darkest + 0.05) / (brightness(rgb(theme.ink)) + 0.05) >= colors.READABLE, theme.main


def test_faint_text_is_readable_where_the_backdrop_is_misty(scene: tuple[str, np.ndarray, np.ndarray]) -> None:
    """글을 읽고 적는 화면의 메뉴에는 흐린 글자(글자색 78%)도 놓인다."""
    found = re.search(r"@utility light \{.*?--mist: ([\d.]+);", STYLE, re.DOTALL)
    assert found
    mist = float(found[1])
    for theme in THEMES:
        darkest = brightness(cells(scene[0], rgb(theme.main), *scene[1:]) * (1 - mist) + mist).min()
        soft = brightness(rgb(theme.ink) * 0.78 + 0.22)
        assert (darkest + 0.05) / (soft + 0.05) >= colors.READABLE, theme.main


def test_the_main_color_shows_in_the_field(scene: tuple[str, np.ndarray, np.ndarray]) -> None:
    """대표 색을 바꾸면 들판이 그 색으로 보이고, 하늘과 호수는 그대로다."""
    name, picture, field = scene
    down, across = {"dawn": (168, 132), "dawn-tall": (112, 48)}[name]  # 호수 한가운데
    assert field[down - 3 : down + 3, across - 8 : across + 8].max() < 0.05
    for main in ("#4A90E2", "#7C6BE0", "#F06292", "#FFB74D"):
        share = (field * min(tint_share(rgb(main)), 0.75))[..., None]
        change = np.abs(color_blend(picture, rgb(main)) - picture) * share
        assert change[180:].mean() > 0.04, main
        assert change[:40].max() < 0.02, main
    assert tint_share(rgb("#5BC55B")) == 0


def test_backdrops_are_small_files() -> None:
    size = {name: (BACKDROPS / f"{name}.webp").stat().st_size for name in (*USUAL, *(f"{name}-field" for name in USUAL), *SEASONS)}
    assert sum(size[name] for name in size if name not in SEASONS) <= 600_000
    assert all(size[name] <= 300_000 for name in SEASONS), size
