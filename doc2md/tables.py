import re
from dataclasses import dataclass
from itertools import groupby

import pymupdf

from .model import Table
from .words import TypedLine, Word, joined

BOUNDARY_TOLERANCE = 1.0
PHRASE_GAP = 0.6
TIGHT_GAP = 0.24
FIGURE = re.compile(r"[^\w\s]*\d[\d.,]*[^\w\s]*")


@dataclass(frozen=True)
class Grid:
    rows: list[tuple[float, float]]
    columns: list[tuple[float, float]]

    @classmethod
    def of(cls, cells: list[list[tuple[float, float, float, float]]]) -> "Grid":
        return cls([(row[0][1], row[0][3]) for row in cells], [(cell[0], cell[2]) for cell in cells[0]])

    def cuts(self, phrase: list[Word]) -> bool:
        solid = [[phrase[0].area.x0, phrase[0].area.x1]]
        for before, word in zip(phrase, phrase[1:]):
            if word.gap(before) < TIGHT_GAP:
                solid[-1][1] = word.area.x1
            else:
                solid.append([word.area.x0, word.area.x1])
        return any(
            start + BOUNDARY_TOLERANCE < left < end - BOUNDARY_TOLERANCE for start, end in solid for left, _ in self.columns[1:]
        )

    def cell(self, words: list[Word]) -> tuple[int, int]:
        area = pymupdf.Rect(words[0].area)
        for word in words[1:]:
            area |= word.area
        return nearest(self.rows, area.y0, area.y1), nearest(self.columns, area.x0, area.x1)


def nearest(bands: list[tuple[float, float]], start: float, end: float) -> int:
    return max(range(len(bands)), key=lambda index: min(end, bands[index][1]) - max(start, bands[index][0]))


def fill_table(cells: list[list[tuple[float, float, float, float]]], lines: list[TypedLine]) -> Table:
    grid = Grid.of(cells)
    contents: list[list[list[str]]] = [[[] for _ in grid.columns] for _ in grid.rows]
    for line in lines:
        for phrase in phrases(line.words):
            for (row, column), group in groupby(assigned(phrase, grid), key=lambda item: item[0]):
                contents[row][column].append(joined([word for _, word in group]))
    return Table(
        tuple(tuple(" ".join(parts) for parts in row) for row in contents if any(row)),
        is_crowded=any(sum(bool(FIGURE.fullmatch(part)) for part in parts) > 1 for row in contents for parts in row),
    )


def assigned(phrase: list[Word], grid: Grid) -> list[tuple[tuple[int, int], Word]]:
    whole = grid.cell(phrase) if grid.cuts(phrase) else None
    return [(whole or grid.cell([word]), word) for word in phrase]


def phrases(words: tuple[Word, ...]) -> list[list[Word]]:
    found = [[words[0]]]
    for word in words[1:]:
        if word.gap(found[-1][-1]) < PHRASE_GAP:
            found[-1].append(word)
        else:
            found.append([word])
    return found
