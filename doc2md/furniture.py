import re
import statistics
from collections import Counter

from .model import Line, Page, Unit

EDGE_BAND = 0.08
MAX_WIDTH = 0.7
MIN_PAGES = 3

ROMAN = r"(?=[ivxlc]{2})c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})"
NUMBER = rf"\d{{1,4}}|{ROMAN}"
EDGE_NUMBER = re.compile(rf"^\W*({NUMBER})\b|\b({NUMBER})\W*$", re.IGNORECASE)
VARIABLE_PART = re.compile(r"\d+|\b[ivxlcdm]{1,7}\b", re.IGNORECASE)
EMPHASIS = re.compile(r"[*_`]+")
ROMAN_VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}


def signature(text: str) -> str:
    return re.sub(r"[^\w#]+", "", VARIABLE_PART.sub("#", text.lower()))


def page_number(text: str) -> str:
    match = EDGE_NUMBER.search(EMPHASIS.sub("", text).strip())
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


def edge_lines(page: Page) -> list[str]:
    if page.facsimile and page.facsimile.lines:
        lines = page.facsimile.lines
        measure = statistics.median(line.width for line in lines)
        return [
            line.text for line in lines
            if not EDGE_BAND < line.bottom < 1 - EDGE_BAND and line.width < measure * MAX_WIDTH
        ]
    lines = [line for line in page.text.splitlines() if line.strip()]
    return [lines[0], lines[-1]] if lines else []


def remove_lines(page: Page, unwanted: set[str]) -> None:
    page.text = "\n".join(line for line in page.text.splitlines() if line not in unwanted).strip()
    if page.facsimile:
        page.facsimile.reading = [
            item for item in page.facsimile.reading
            if not (isinstance(item, Line) and item.text in unwanted)
        ]


def strip_furniture(pages: list[Page]) -> None:
    pages = [page for page in pages if page.unit is Unit.PAGE]
    edges = [edge_lines(page) for page in pages]
    appearances = Counter(key for lines in edges for key in {signature(line) for line in lines})
    running = {key for key, count in appearances.items() if key and count >= MIN_PAGES}

    numbers = []
    for page, lines in zip(pages, edges):
        repeated = [line for line in lines if signature(line) in running]
        remove_lines(page, set(repeated))
        numbers.append(next(filter(None, map(page_number, repeated)), ""))

    for page, number in zip(pages, keep_ascending(numbers)):
        page.printed_number = number
