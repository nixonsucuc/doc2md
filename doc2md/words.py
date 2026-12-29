import math
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, replace

import pymupdf

WORD_GAP = 0.15
SAME_BASELINE = 0.3
RAISED_MIN_LIFT = 0.2
RAISED_MAX_LIFT = 0.55
RAISED_TOUCHING_LIFT = 0.9
RAISED_MAX_SIZE = 0.75
TEXT_FLAGS = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP | pymupdf.TEXT_IGNORE_ACTUALTEXT
PAINTED = pymupdf.mupdf.FZ_STEXT_FILLED | pymupdf.mupdf.FZ_STEXT_STROKED
CLIPPED = pymupdf.mupdf.FZ_STEXT_CLIPPED
TICKS = str.maketrans("345678", "✓✔✕✖✗✘")
RIGHT_TO_LEFT = {"R", "AL"}
STYLES = pymupdf.TEXT_FONT_BOLD | pymupdf.TEXT_FONT_ITALIC | pymupdf.TEXT_FONT_MONOSPACED
HORIZONTAL = (1.0, 0.0)


@dataclass(frozen=True)
class Word:
    text: str
    area: pymupdf.Rect
    start: float
    end: float
    baseline: float
    size: float
    style: int = 0
    raised: bool = False
    url: str = ""
    spaced: bool = False

    def gap(self, other: "Word") -> float:
        if abs(self.baseline - other.baseline) > RAISED_TOUCHING_LIFT * max(self.size, other.size):
            return math.inf
        return max(self.start - other.end, other.start - self.end) / max(self.size, other.size)

    def stands_apart_from(self, before: "Word") -> bool:
        return self.spaced or self.gap(before) > WORD_GAP

    def continues(self, word: "Word") -> bool:
        larger = max(self.size, word.size)
        changes_level = (
            min(self.size, word.size) <= RAISED_MAX_SIZE * larger
            and abs(self.baseline - word.baseline) > RAISED_MIN_LIFT * larger
        )
        return self.gap(word) <= WORD_GAP and self.raised == word.raised and not changes_level

    def extended(self, letter: "Word") -> "Word":
        return replace(
            self, text=self.text + letter.text, area=self.area | letter.area,
            start=min(self.start, letter.start), end=max(self.end, letter.end),
        )


@dataclass(frozen=True)
class TypedLine:
    words: tuple[Word, ...]
    is_level: bool = True

    @property
    def area(self) -> pymupdf.Rect:
        area = pymupdf.Rect(self.words[0].area)
        for word in self.words[1:]:
            area |= word.area
        return area

    @property
    def text(self) -> str:
        return joined(self.words)


def joined(words: tuple[Word, ...] | list[Word]) -> str:
    text = ""
    for before, word in zip([None, *words], words):
        text += (" " if before and word.stands_apart_from(before) else "") + (f"<sup>{word.text}</sup>" if word.raised else word.text)
    return text


def read_lines(sheet: pymupdf.Page) -> list[TypedLine]:
    links = [(link["from"], (link.get("uri") or "").strip()) for link in sheet.get_links() if link.get("uri")]
    lines: dict[tuple, TypedLine] = {}
    for block in sheet.get_text("rawdict", flags=TEXT_FLAGS, clip=pymupdf.INFINITE_RECT())["blocks"]:
        for line in block["lines"]:
            words = [linked(word, links) for word in spell(line) if centre(word.area) in sheet.rect]
            if words:
                typed = TypedLine(tuple(words), abs(line["dir"][1]) < 0.01)
                lines.setdefault((typed.text, *map(round, typed.area)), typed)
    return list(lines.values())


def spell(line: dict) -> Iterator[Word]:
    across, down = line["dir"]
    word: Word | None = None
    spaced = False
    for span in line["spans"]:
        painted = span["alpha"] and span["char_flags"] & PAINTED
        if not (painted or span["char_flags"] & CLIPPED):
            continue
        ticks = TICKS if "Dingbats" in span["font"] else {}
        for character in span["chars"]:
            if character["c"].isspace():
                if word:
                    yield word
                word, spaced = None, True
                continue
            box = pymupdf.Rect(character["bbox"])
            along = [x * across + y * down for x in (box.x0, box.x1) for y in (box.y0, box.y1)]
            x, y = character["origin"]
            letter = Word(
                character["c"].translate(ticks), box, min(along), max(along), y * across - x * down, span["size"],
                span["flags"] & STYLES, bool(span["flags"] & pymupdf.TEXT_FONT_SUPERSCRIPT), spaced=spaced,
            )
            spaced = False
            if word and letter.continues(word):
                word = word.extended(letter)
            else:
                if word:
                    yield word
                word = letter
    if word:
        yield word


def linked(word: Word, links: list[tuple[pymupdf.Rect, str]]) -> Word:
    return next((replace(word, url=url) for area, url in links if centre(word.area) in area), word)


def centre(box: pymupdf.Rect) -> pymupdf.Point:
    return (box.tl + box.br) / 2


def on_one_line(pieces: list[TypedLine]) -> list[TypedLine]:
    if not all(piece.is_level for piece in pieces):
        return pieces
    rows: list[list[TypedLine]] = []
    for piece in sorted(pieces, key=lambda piece: base(piece).baseline):
        if rows and any(share_a_line(base(earlier), base(piece)) for earlier in rows[-1]):
            rows[-1].append(piece)
        else:
            rows.append([piece])
    return [raise_marks(TypedLine(tuple(word for piece in in_reading_order(row) for word in piece.words))) for row in rows]


def in_reading_order(row: list[TypedLine]) -> list[TypedLine]:
    letters = [unicodedata.bidirectional(letter) for piece in row for letter in piece.text]
    backwards = sum(kind in RIGHT_TO_LEFT for kind in letters) > letters.count("L")
    return sorted(row, key=lambda piece: -piece.area.x1 if backwards else piece.area.x0)


def share_a_line(above: Word, below: Word) -> bool:
    size = max(above.size, below.size)
    reach = SAME_BASELINE
    if above.size <= RAISED_MAX_SIZE * below.size:
        touching = max(above.start - below.end, below.start - above.end) < SAME_BASELINE * size
        reach = RAISED_TOUCHING_LIFT if touching else RAISED_MAX_LIFT
    return below.baseline - above.baseline < reach * size


def raise_marks(line: TypedLine) -> TypedLine:
    body = base(line)
    return TypedLine(tuple(
        replace(word, raised=True)
        if word.size <= RAISED_MAX_SIZE * body.size and body.baseline - word.baseline > RAISED_MIN_LIFT * body.size
        else word
        for word in line.words
    ))


def base(line: TypedLine) -> Word:
    return max(line.words, key=lambda word: word.size)
