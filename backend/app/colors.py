"""대표 색과 배경 사진 위에서 글자가 잘 보이도록 색과 농도를 계산한다. 기준은 WCAG의 대비 4.5:1."""

from app.config import Theme

READABLE = 4.5
WHITE = "#FFFFFF"


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def mix(color: str, other: str, share: float) -> str:
    """color를 share만큼, 나머지는 other를 섞는다."""
    return "#" + "".join(f"{round(a * share + b * (1 - share)):02X}" for a, b in zip(_rgb(color), _rgb(other), strict=True))


def luminance(color: str) -> float:
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in _rgb(color)))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(color: str, other: str) -> float:
    low, high = sorted((luminance(color), luminance(other)))
    return (high + 0.05) / (low + 0.05)


def theme_for(main: str) -> Theme | None:
    """대표 색에 맞는 글자, 버튼, 바탕색. 어두워서 글자색을 맞출 수 없으면 None."""
    main = main.upper()
    paper = mix(main, WHITE, 0.07)
    shades = [mix(main, "#000000", step / 50) for step in range(50, -1, -1)]
    button = next(shade for shade in shades if contrast(shade, paper) >= READABLE)
    # 흐린 글자(글자색 78%)도 바탕 위에서 읽을 수 있어야 하므로 아주 어두운 색을 고른다.
    ink = next((shade for shade in shades if contrast(shade, main) >= READABLE and contrast(shade, WHITE) >= 12), None)
    return Theme(main=main, ink=ink, button=button, paper=paper) if ink else None


def readable(theme: Theme) -> bool:
    pairs = ((theme.ink, theme.main), (theme.ink, theme.paper), (theme.button, theme.paper), (theme.button, WHITE))
    return all(contrast(color, other) >= READABLE for color, other in pairs)


def veil(theme: Theme, shade: float) -> float:
    """사진을 바탕색(paper)으로 덮는 농도. 가장 어두운 곳에서도 글자색(ink)이 보이는 가장 옅은 값."""
    level = round(shade * 255)
    darkest = f"#{level:02X}{level:02X}{level:02X}"
    steps = (step / 100 for step in range(0, 101))
    return next((step for step in steps if contrast(theme.ink, mix(theme.paper, darkest, step)) >= READABLE), 1.0)
