from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

from .model import Figure, Kind

MIN_SIDE = 50
LINE_ART_MAX_COLORS = 64
LINE_ART_MIN_EDGES = 0.02
LOGO_MAX_SHORT_SIDE = 200
LOGO_MAX_ASPECT = 3.0

PHOTO_MIN_COLORS = 280
PHOTO_MIN_SPREAD = 60
PHOTO_MIN_EDGES = 0.05
PHOTO_MAX_EDGES = 0.06
PHOTO_MAX_PAPER = 0.05
PHOTO_MAX_DOMINANT_TONE = 0.35
PAPER_LUMINANCE = 235
TONE_HALFWIDTH = 12

DIAGRAM_MAX_EDGES = 0.06
DIAGRAM_MIN_LABELS = 4
DIAGRAM_MAX_WORDS_PER_LINE = 8.0


@dataclass(frozen=True)
class Pixels:
    short_side: int
    aspect: float
    colors: int
    spread: float
    edges: float
    paper: float
    dominant_tone: float


def measure(path: Path) -> Pixels:
    with Image.open(path) as opened:
        rgb = opened.convert("RGB")
    palette = rgb.resize((100, 100), Image.Resampling.NEAREST).getcolors(10_000)
    gray = rgb.convert("L")
    histogram = gray.resize((200, 200), Image.Resampling.BILINEAR).histogram()
    total = sum(histogram)
    mode = histogram.index(max(histogram))
    short_side, long_side = sorted(rgb.size)
    return Pixels(
        short_side=short_side,
        aspect=long_side / short_side,
        colors=len(palette),
        spread=ImageStat.Stat(gray).stddev[0],
        edges=ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).mean[0] / 255,
        paper=sum(histogram[PAPER_LUMINANCE:]) / total,
        dominant_tone=sum(histogram[max(0, mode - TONE_HALFWIDTH):mode + TONE_HALFWIDTH + 1]) / total,
    )


def classify(pixels: Pixels) -> Kind:
    if pixels.short_side < MIN_SIDE:
        return Kind.DECORATION

    if pixels.colors <= LINE_ART_MAX_COLORS:
        if pixels.short_side < LOGO_MAX_SHORT_SIDE and pixels.aspect < LOGO_MAX_ASPECT:
            return Kind.DECORATION
        return Kind.FLAT_ART if pixels.edges < LINE_ART_MIN_EDGES else Kind.TEXT

    is_busy_photo = pixels.spread > PHOTO_MIN_SPREAD and pixels.edges > PHOTO_MIN_EDGES
    is_smooth_photo = (
        pixels.paper < PHOTO_MAX_PAPER
        and pixels.dominant_tone < PHOTO_MAX_DOMINANT_TONE
        and pixels.edges < PHOTO_MAX_EDGES
    )
    if pixels.colors > PHOTO_MIN_COLORS and (is_busy_photo or is_smooth_photo):
        return Kind.PHOTO
    return Kind.TEXT


def typical_line_length(word_counts: list[int]) -> float:
    return sum(count * count for count in word_counts) / sum(word_counts)


def reads_as_diagram(figure: Figure) -> bool:
    word_counts = [len(line.text.split()) for line in figure.lines if line.text.strip()]
    return (
        figure.kind is Kind.TEXT
        and figure.edge_density < DIAGRAM_MAX_EDGES
        and len(word_counts) >= DIAGRAM_MIN_LABELS
        and typical_line_length(word_counts) < DIAGRAM_MAX_WORDS_PER_LINE
    )
