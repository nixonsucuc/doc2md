from dataclasses import dataclass, field
from enum import Enum
from itertools import groupby
from pathlib import Path


def counted(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


class Kind(Enum):
    DECORATION = "decoration"
    FLAT_ART = "flat art"
    PHOTO = "photo"
    SCAN = "scan"
    TEXT = "text"
    DIAGRAM = "diagram"


@dataclass(frozen=True)
class Line:
    text: str
    left: float
    bottom: float
    width: float
    height: float


@dataclass(frozen=True)
class Table:
    rows: tuple[tuple[str, ...], ...]


Reading = list[Line | Table]


@dataclass
class Figure:
    path: Path
    href: str = ""
    alt: str = ""
    kind: Kind | None = None
    edge_density: float = 0.0
    reading: Reading = field(default_factory=list)
    description: str = ""

    @property
    def lines(self) -> list[Line]:
        return [item for item in self.reading if isinstance(item, Line)]


@dataclass(frozen=True)
class Link:
    anchor: str
    url: str


class Unit(Enum):
    PAGE = "page"
    SLIDE = "slide"
    WHOLE = "whole"


@dataclass
class Page:
    text: str = ""
    figures: list[Figure] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    facsimile: Figure | None = None
    lines: list[Line] = field(default_factory=list)
    printed_number: str = ""
    reader_notes: list[str] = field(default_factory=list)
    unit: Unit = Unit.WHOLE
    file: str = ""

    @property
    def all_figures(self) -> list[Figure]:
        return [self.facsimile, *self.figures] if self.facsimile else self.figures


@dataclass
class Document:
    pages: list[Page]
    title: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def files(self) -> list[tuple[str, list[Page]]]:
        return [(name, list(pages)) for name, pages in groupby(self.pages, key=lambda page: page.file)]

    @property
    def figures(self) -> list[Figure]:
        return [figure for page in self.pages for figure in page.all_figures]
