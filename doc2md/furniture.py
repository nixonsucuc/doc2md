import re
from collections import Counter

from .layout import typical
from .model import Line, Page, Unit

EDGE_BAND = 0.08
MAX_WIDTH = 0.7
MIN_PAGES = 3

ROMAN = r"(?=[ivxlc]{2})c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})"
NUMBER = rf"[1-9]\d{{0,3}}|{ROMAN}"
EDGE_NUMBER = re.compile(rf"^\W*({NUMBER})\b|\b({NUMBER})\W*$", re.IGNORECASE)
VARIABLE_PART = re.compile(r"\d+|\b[ivxlcdm]{1,7}\b", re.IGNORECASE)
MARKUP = re.compile(r"</?\w+>|[*_#`]+")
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


def scanned_edges(page: Page) -> list[tuple[str, Line]]:
    if not page.facsimile or not page.facsimile.lines:
        return []
    lines = page.facsimile.lines
    measure = typical([line.width for line in lines], [line.text for line in lines])
    return [(line.text, line) for line in lines if in_margin(line) and line.width < measure * MAX_WIDTH]


def typed_edges(page: Page) -> list[tuple[str, str]]:
    return [(plain(text), text) for text in (*page.header, *page.footer)]


def plain(markdown: str) -> str:
    return " ".join(MARKUP.sub("", markdown).split())


def keys(text: str, index: int) -> set[str]:
    number = page_number(text)
    return {signature(text), f"page{numeric(number) - index}" if number else ""} - {""}


def strip_furniture(pages: list[Page]) -> None:
    pages = [page for page in pages if page.unit is Unit.PAGE]
    edges = [[*scanned_edges(page), *typed_edges(page)] for page in pages]
    appearances = Counter(
        key for index, found in enumerate(edges) for key in set().union(*(keys(text, index) for text, _ in found))
    )
    running = {key for key, count in appearances.items() if count >= MIN_PAGES}
    printed = {
        key: keep_ascending([
            next((page_number(text) for text, _ in found if key in keys(text, index)), "")
            for index, found in enumerate(edges)
        ])
        for key in running
    }

    numbers = []
    for index, (page, found) in enumerate(zip(pages, edges)):
        repeated = [(keys(text, index) & running, edge) for text, edge in found if keys(text, index) & running]
        gone = [edge for _, edge in repeated]
        page.header = [text for text in page.header if text not in gone]
        page.footer = [text for text in page.footer if text not in gone]
        if page.facsimile:
            page.facsimile.reading = [item for item in page.facsimile.reading if item not in gone]
        numbers.append(next((printed[key][index] for found_keys, _ in repeated for key in found_keys if printed[key][index]), ""))

    for page, number in zip(pages, keep_ascending(numbers)):
        page.printed_number = number
