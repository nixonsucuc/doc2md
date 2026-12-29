import io
import zipfile
from datetime import date, datetime, time
from pathlib import Path
from xml.etree import ElementTree

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from .images import ImageFolder
from .layout import render_table
from .model import Document, Page, Table, counted

THREADED = "{http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments}"
Threads = dict[str, list[tuple[str, str]]]


def read_spreadsheet(path: Path, images: ImageFolder) -> Document:
    data = path.read_bytes()
    values = load_workbook(io.BytesIO(data), data_only=True)
    formulas = load_workbook(io.BytesIO(data))
    document = Document([])
    threads = read_threads(data)
    unplaced = set(threads)
    for sheet in (formulas[name] for name in formulas.sheetnames):
        if not isinstance(sheet, Worksheet):
            document.warnings.append(f"Sheet {sheet.title}: chart not converted")
            continue
        document.pages.append(read_sheet(values[sheet.title], images, threads, unplaced))
        if sheet._charts:
            document.warnings.append(f"Sheet {sheet.title}: {counted(len(sheet._charts), 'chart')} not converted")
        uncalculated = [
            cell.coordinate for row in sheet.iter_rows() for cell in row
            if cell.data_type == "f" and values[sheet.title][cell.coordinate].value is None
        ]
        if uncalculated:
            document.warnings.append(
                f"Sheet {sheet.title}: {counted(len(uncalculated), 'formula')} without a saved result, first at {uncalculated[0]}. "
                "Open and save the file in a spreadsheet app, then convert it again."
            )
    if unplaced:
        document.warnings.append(f"{counted(len(unplaced), 'threaded comment')} not converted")
    return document


def read_threads(data: bytes) -> Threads:
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        def parts(folder: str) -> list[ElementTree.Element]:
            return [ElementTree.fromstring(package.read(name)) for name in package.namelist() if name.startswith(folder)]

        people = {
            person.get("id"): person.get("displayName")
            for part in parts("xl/persons/") for person in part.iter(f"{THREADED}person")
        }
        threads: Threads = {}
        for part in parts("xl/threadedComments/"):
            for comment in part.iter(f"{THREADED}threadedComment"):
                root = comment.get("parentId") or comment.get("id", "")
                author = people.get(comment.get("personId")) or "Unknown author"
                threads.setdefault(root, []).append((author, comment.findtext(f"{THREADED}text", "")))
    return threads


def cell_comments(sheet: Worksheet, threads: Threads, unplaced: set[str]) -> str:
    entries = []
    for row in sheet.iter_rows():
        for cell in row:
            comment = getattr(cell, "comment", None)
            if comment is None:
                continue
            root = comment.author.removeprefix("tc=")
            unplaced.discard(root)
            for author, text in threads.get(root, [(comment.author, comment.text)]):
                entries.append(f"- {cell.coordinate} ({author}): {' '.join(text.split())}")
    return "\n".join(["**Comments:**", "", *entries]) if entries else ""


def read_sheet(sheet: Worksheet, images: ImageFolder, threads: Threads, unplaced: set[str]) -> Page:
    rows = [tuple(show(cell.value, cell.number_format) for cell in row) for row in sheet.iter_rows()]
    title = f"## {sheet.title}" + (" (hidden)" if sheet.sheet_state != "visible" else "")
    body = [title, *map(render_block, blocks(rows)), cell_comments(sheet, threads, unplaced)]
    page = Page(text="\n\n".join(filter(None, body)))
    for number, picture in enumerate(sheet._images, 1):
        name = f"{sheet.title} picture {number}"
        figure = images.add(picture._data(), alt=name)
        if figure is None:
            images.unread.append(name)
        else:
            page.figures.append(figure)
    return page


def render_block(table: Table) -> str:
    is_lone_cell = len(table.rows) == 1 and len(table.rows[0]) == 1
    return table.rows[0][0] if is_lone_cell else render_table(table)


def blocks(rows: list[tuple[str, ...]]) -> list[Table]:
    tables, current = [], []
    for row in [*rows, ()]:
        if any(row):
            current.append(row)
        elif current:
            tables.append(Table(trimmed(current)))
            current = []
    return tables


def trimmed(rows: list[tuple[str, ...]]) -> tuple[tuple[str, ...], ...]:
    used = [index for index in range(len(rows[0])) if any(row[index] for row in rows)]
    return tuple(row[used[0]:used[-1] + 1] for row in rows)


def show(value: object, number_format: str) -> str:
    match value:
        case None:
            return ""
        case bool():
            return str(value).upper()
        case datetime() if value.time() == time():
            return value.date().isoformat()
        case datetime():
            return value.isoformat(" ", "minutes")
        case date() | time():
            return value.isoformat()
        case float() | int() if number_format.endswith("%"):
            return f"{value * 100:.10g}%"
        case float():
            return f"{value:.15g}"
        case _:
            return " ".join(str(value).split())
