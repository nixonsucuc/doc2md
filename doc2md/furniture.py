import re
import statistics
from collections import Counter

from .layout import HEADING_HEIGHT, typical
from .model import Line, Page, Unit

EDGE_BAND = 0.08
MAX_WIDTH = 0.7
MIN_PAGES = 3

ROMAN = r"(?=[ivxlc]{2})c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})"
NUMBER = rf"\d{{1,4}}|{ROMAN}"
EDGE_NUMBER = re.compile(rf"^\W*({NUMBER})\b|\b({NUMBER})\W*$", re.IGNORECASE)
VARIABLE_PART = re.compile(r"\d+|\b[ivxlcdm]{1,7}\b", re.IGNORECASE)
BARE_NUMBER = re.compile(NUMBER, re.IGNORECASE)
WORD = re.compile(r"[^\W_]+")
TAG = re.compile(r"</?\w+>")
ROMAN_VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}


def signature(text: str) -> str:
    return re.sub(r"[^\w#]+", "", VARIABLE_PART.sub("#", text.lower()))


def page_number(text: str) -> str:
    match = EDGE_NUMBER.search(text.strip())
    return (match.group(1) or match.group(2)) if match else ""


def numeric(number: str) -> int:
    if number.isdigit():
        return int(number)
    values = [ROMAN_VALUES[character] for character in number.lower()]
    return sum(
        -value if value < following else value
        for value, following in zip(values, [*values[1:], 0])
    )


def keep_ascending(numbers: list[str]) -> list[str]:
    chains: dict[int, list[int]] = {}
    for index, number in enumerate(numbers):
        if number:
            earlier = [
                chain for last, chain in chains.items()
                if numeric(numbers[last]) < numeric(number)
            ]
            chains[index] = [*max(earlier, key=len, default=[]), index]
    longest = max(chains.values(), key=len, default=[])
    keep = set(longest) if len(longest) * 2 > len(chains) else set()
    return [number if index in keep else "" for index, number in enumerate(numbers)]


def in_margin(line: Line) -> bool:
    return not EDGE_BAND < line.bottom < 1 - EDGE_BAND


def candidates(page: Page, index: int) -> list[tuple[str, Line]]:
    if page.facsimile and page.facsimile.lines:
        lines = page.facsimile.lines
        measure = typical([line.width for line in lines], [line.text for line in lines])
        return [
            (signature(line.text), line) for line in lines
            if in_margin(line) and line.width < measure * MAX_WIDTH
        ]
    if not page.lines:
        return []

    body_height = statistics.median_low(line.height for line in page.lines)
    found = [
        (signature(line.text), line) for line in page.lines
        if in_margin(line) and line.height < body_height * HEADING_HEIGHT
    ]
    for outermost in (max(page.lines, key=lambda line: line.bottom), min(page.lines, key=lambda line: line.bottom)):
        if not in_margin(outermost) and BARE_NUMBER.fullmatch(outermost.text):
            found.append((f"page{numeric(outermost.text) - index}", outermost))
    return found


def words_in(*texts: str) -> Counter[str]:
    return Counter(word for text in texts for word in WORD.findall(TAG.sub("", text.lower())))


def without_edges(page: Page, furniture: list[Line]) -> str:
    body = [line.text for line in page.lines if line not in furniture]
    surplus = words_in(page.text) - words_in(*body)
    lines = page.text.strip().splitlines()
    for edge, half in ((0, [line for line in furniture if line.bottom >= 0.5]),
                       (-1, [line for line in furniture if line.bottom < 0.5])):
        removable = words_in(*(line.text for line in half)) & surplus
        while lines:
            words = words_in(lines[edge])
            if lines[edge].strip() and not (words and words <= removable):
                break
            removable -= words
            surplus -= words
            lines.pop(edge)
    return "\n".join(lines)


def strip_furniture(pages: list[Page]) -> None:
    pages = [page for page in pages if page.unit is Unit.PAGE]
    edges = [candidates(page, index) for index, page in enumerate(pages)]
    appearances = Counter(key for found in edges for key in {key for key, _ in found})
    running = {key for key, count in appearances.items() if key and count >= MIN_PAGES}

    counts = {
        key: keep_ascending([
            next((page_number(line.text) for found_key, line in found if found_key == key), "") for found in edges
        ])
        for key in running
    }

    numbers = []
    for index, (page, found) in enumerate(zip(pages, edges)):
        repeated = [line for key, line in found if key in running]
        page.text = without_edges(page, repeated)
        if page.facsimile:
            page.facsimile.reading = [item for item in page.facsimile.reading if item not in repeated]
        numbers.append(next(filter(None, (counts[key][index] for key, _ in found if key in running)), ""))

    for page, number in zip(pages, keep_ascending(numbers)):
        page.printed_number = number
