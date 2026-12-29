import math
import re
import statistics
from dataclasses import dataclass
from itertools import accumulate

from .model import Line, Reading, Table

PARAGRAPH_GAP = 1.4
HEADING_HEIGHT = 1.3
HEADING_MAX_WORDS = 8
HEADING_MAX_WIDTH = 0.8
COLUMN_JUMP = 0.05
INDENT = 0.015
SAME_ROW = 0.5
MAX_PITCH_IN_LINE_HEIGHTS = 4.0
USUAL_PITCH_IN_LINE_HEIGHTS = 1.5

LIST_MARKER = re.compile(r"^\s*(?:([•·◦‣▪–—*+-])|(\d{1,3}|[a-z])[.)])\s+(?=\S)")
SENTENCE_ENDINGS = tuple(",;:.!?-–—")
CLOSING_QUOTES = "\"'’”"


@dataclass
class Block:
    text: str
    marker: str = ""

    def render(self) -> str:
        return f"{self.marker} {self.text}" if self.marker else self.text


def split_marker(text: str) -> tuple[str, str]:
    match = LIST_MARKER.match(text)
    if not match:
        return "", text
    bullet, ordinal = match.groups()
    return ("-" if bullet else f"{ordinal}."), text[match.end():].strip()


def reads_like_heading(text: str) -> bool:
    return (
        len(text.split()) <= HEADING_MAX_WORDS
        and not text.rstrip(CLOSING_QUOTES).endswith(SENTENCE_ENDINGS)
        and any(character.isalpha() for character in text)
    )


def typical(measures: list[float], texts: list[str]) -> float:
    ordered = sorted(zip(measures, map(len, texts)))
    characters = list(accumulate(length for _, length in ordered))
    return next((measure for (measure, _), passed in zip(ordered, characters) if passed * 2 > characters[-1]), 0.0)


def letter_size(line: Line) -> float:
    return math.sqrt(line.height * line.width / len(line.text))


def render_table(table: Table) -> str:
    width = max(len(row) for row in table.rows)
    rows = [
        [" ".join(cell.split()).replace("|", "\\|") for cell in row] + [""] * (width - len(row))
        for row in table.rows
    ]
    rows.insert(1, ["---"] * width)
    return "\n".join("| " + " | ".join(row) + " |" for row in rows)


def reflow(reading: Reading) -> str:
    items = [item for item in reading if (item.rows if isinstance(item, Table) else item.text.strip())]
    lines = [item for item in items if isinstance(item, Line)]
    if not items:
        return ""

    line_height = statistics.median(line.height for line in lines) if lines else 0.0
    line_width = statistics.median(line.width for line in lines) if lines else 0.0
    texts = [line.text for line in lines]
    full_width = HEADING_MAX_WIDTH * typical([line.width for line in lines], texts)
    title_size = HEADING_HEIGHT * typical([letter_size(line) for line in lines], texts)
    drops = [above.bottom - line.bottom for above, line in zip(lines, lines[1:])]
    pitches = [drop for drop in drops if 0 < drop < MAX_PITCH_IN_LINE_HEIGHTS * line_height]
    pitch = statistics.median(pitches) if pitches else USUAL_PITCH_IN_LINE_HEIGHTS * line_height
    paragraph_gap = PARAGRAPH_GAP * pitch
    title_gap = PARAGRAPH_GAP * typical(pitches, [text for text, drop in zip(texts, drops) if drop in pitches])

    blocks: list[Block] = []
    current: Block | None = None

    for above, item, below in zip([None, *items], items, [*items[1:], None]):
        if isinstance(item, Table):
            blocks.append(Block(render_table(item)))
            current = None
            continue

        text = item.text.strip()
        marker, content = split_marker(text)

        starts_run = not isinstance(above, Line)
        drop = 0.0 if starts_run else above.bottom - item.bottom
        same_row = not starts_run and abs(drop) < SAME_ROW * max(item.height, above.height)
        new_column = drop < -COLUMN_JUMP
        separated = drop > paragraph_gap
        indented = (
            not starts_run
            and not new_column
            and not same_row
            and not (current and current.marker)
            and item.left > above.left + INDENT
        )
        isolated_above = starts_run or new_column or separated or indented
        gap_below = item.bottom - below.bottom if isinstance(below, Line) else 1.0
        isolated_below = gap_below > paragraph_gap or gap_below < 0
        stands_over_text = isinstance(below, Line) and gap_below > title_gap and below.width > full_width

        is_heading = (
            not marker
            and not same_row
            and reads_like_heading(text)
            and isolated_above
            and (
                (
                    item.width < HEADING_MAX_WIDTH * line_width
                    and (item.height > HEADING_HEIGHT * line_height or (text.isupper() and isolated_below))
                )
                or (item.width < full_width and stands_over_text and letter_size(item) > title_size)
            )
        )

        if is_heading:
            blocks.append(Block(text, "##"))
            current = None
        elif current is None or marker or isolated_above:
            current = Block(content, marker)
            blocks.append(current)
        else:
            current.text += f" {text}"

    return "\n\n".join(block.render() for block in blocks)


WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
WRAPPED_WORD = re.compile(r"([^\W\d_]{2,})-(?: +|\n)([^\W\d_]+)(-?)")
CODE_BLOCK = re.compile(r"(^```.*?^```)", re.DOTALL | re.MULTILINE)
COMPOUND_PART_MIN_LENGTH = 4
SUSPENDED_HYPHEN = {"and", "or", "to", "y", "o", "e", "u"}


def vocabulary(texts: list[str]) -> set[str]:
    return {word.lower() for text in texts for word in WORD.findall(WRAPPED_WORD.sub(" ", text))}


def rejoin_wrapped_words(text: str, known: set[str]) -> str:
    def rejoin(match: re.Match) -> str:
        head, tail, continues = match.groups()
        joined, compound = head + tail, f"{head}-{tail}"
        if continues:
            return compound + continues
        if tail in SUSPENDED_HYPHEN:
            return match.group()
        if joined.lower() in known:
            return joined
        joins_two_words = all(
            len(part) >= COMPOUND_PART_MIN_LENGTH and part.lower() in known for part in (head, tail)
        )
        is_compound = compound.lower() in known or joins_two_words or not tail.islower()
        return compound if is_compound else joined

    return "".join(
        part if part.startswith("```") else WRAPPED_WORD.sub(rejoin, part) for part in CODE_BLOCK.split(text)
    )
