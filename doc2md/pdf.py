import hashlib
import re
import statistics
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from . import regions
from .images import ImageFolder
from .layout import LIST_MARKER
from .model import Document, Figure, Kind, Link, Page, Unit, numbered
from .regions import Region, Role
from .second_reading import SecondReader

RENDER_DPI = 200
RENDER_MAX_LONG_SIDE = 2600
RENDER_QUALITY = 85

DIAGRAM_MIN_DRAWINGS = 20
DIAGRAM_MIN_LINES = 8
DIAGRAM_MAX_LINE_LENGTH = 20.0
DIAGRAM_MAX_IMAGES = 2

SCAN_MIN_COVER = 0.5
GARBLED_MIN_SHARE = 0.1
UNKNOWN_CHARACTER = "\N{REPLACEMENT CHARACTER}"

MARKED_TEXT = {"Highlight": "Highlighted", "Underline": "Underlined", "Squiggly": "Underlined", "StrikeOut": "Crossed out"}
WRITTEN_NOTES = {"Text", "FreeText"}
DEFAULT_TITLES = {"untitled", "document", "microsoft word document", "pdf document"}
FILENAME_TITLE = re.compile(r".*\.(pdf|docx?|indd|ai|qxd)|[\d\s.\-_]+", re.IGNORECASE)


class UnreadablePdf(Exception):
    pass


@dataclass
class Findings:
    garbled: list[int] = field(default_factory=list)
    hidden: list[int] = field(default_factory=list)
    doubtful: list[int] = field(default_factory=list)

    def warnings(self) -> Iterator[str]:
        if self.garbled:
            yield f"Read {numbered('page', self.garbled)} as a scan because the embedded text was unreadable"
        if self.hidden:
            yield f"Left out text that cannot be seen on {numbered('page', self.hidden)}"
        if self.doubtful:
            yield (
                f"Two readings of {numbered('page', self.doubtful)} disagree. "
                "Check figures from there against the original"
            )


def read_pdf(path: Path, images: ImageFolder, scans: ImageFolder, as_scan: bool = False) -> Document:
    try:
        pdf = pymupdf.open(path, filetype="pdf")
    except pymupdf.FileDataError as error:
        raise UnreadablePdf("it is not a valid PDF. Check that it opens in another app.") from error
    with pdf:
        if pdf.needs_pass:
            raise UnreadablePdf("it is password-protected. Save an unlocked copy and try again.")
        document = Document(pages=[], title=declared_title(pdf))
        margins = [(read_links(sheet), read_notes(sheet)) for sheet in pdf]
        unseen = [regions.erase_unseen_text(sheet) for sheet in pdf]
        findings = Findings()
        try:
            layouts = regions.read(pdf)
        except Exception as error:
            document.warnings.append(f"Only plain text was read, without headings or tables: {error}")
            layouts = [[Region(Role.BODY, sheet.rect, sheet.get_text())] for sheet in pdf]
        seen: set[bytes] = set()
        with SecondReader(path) as second_reader:
            for sheet, layout, (links, notes) in zip(pdf, layouts, margins):
                number = sheet.number + 1
                page = Page(links=links, reader_notes=notes, unit=Unit.PAGE)
                document.pages.append(page)
                garbled = is_garbled(layout)
                if garbled and not as_scan:
                    findings.garbled.append(number)
                if as_scan or garbled or is_scanned(sheet, layout):
                    page.facsimile = render(sheet, sheet.rect, scans, Kind.SCAN)
                    continue
                if unseen[sheet.number]:
                    findings.hidden.append(number)
                if is_drawn_as_diagram(sheet, layout):
                    page.facsimile = render(sheet, sheet.rect, images, Kind.DIAGRAM)
                compose(page, sheet, layout, images, seen)
                if second_reader.disputed(sheet.number, layout, unseen[sheet.number]):
                    findings.doubtful.append(number)
        document.warnings += findings.warnings()
    return document


def compose(page: Page, sheet: pymupdf.Page, layout: list[Region], images: ImageFolder, seen: set[bytes]) -> None:
    body = []
    for region in layout:
        if region.role is Role.HEADER:
            page.header.append(region.text)
        elif region.role is Role.FOOTER:
            page.footer.append(region.text)
        elif region.role is Role.PICTURE and not page.facsimile:
            figure = cut_out(sheet, region, images, seen)
            if figure:
                page.figures.append(figure)
                body.append(figure.markdown)
        else:
            body.append(region.text)
    body = [text for text in body if text]
    for text, following in zip(body, [*body[1:], ""]):
        page.text += text + ("\n" if LIST_MARKER.match(text) and LIST_MARKER.match(following) else "\n\n")


def is_garbled(layout: list[Region]) -> bool:
    text = "".join("".join(region.text.split()) for region in layout)
    return bool(text) and text.count(UNKNOWN_CHARACTER) / len(text) >= GARBLED_MIN_SHARE


def is_scanned(sheet: pymupdf.Page, layout: list[Region]) -> bool:
    if any(region.role in (Role.BODY, Role.TABLE) and region.text for region in layout):
        return False
    pictured = sum(abs(pymupdf.Rect(image["bbox"]) & sheet.rect) for image in sheet.get_image_info())
    if pictured:
        return pictured / abs(sheet.rect) >= SCAN_MIN_COVER
    return not any(region.text for region in layout) and bool(sheet.get_cdrawings())


def is_drawn_as_diagram(sheet: pymupdf.Page, layout: list[Region]) -> bool:
    lengths = [len(line.text) for region in layout if region.role is Role.BODY for line in region.lines]
    return (
        len(lengths) >= DIAGRAM_MIN_LINES
        and statistics.mean(lengths) <= DIAGRAM_MAX_LINE_LENGTH
        and len(sheet.get_images()) <= DIAGRAM_MAX_IMAGES
        and len(sheet.get_cdrawings()) >= DIAGRAM_MIN_DRAWINGS
    )


def cut_out(sheet: pymupdf.Page, region: Region, folder: ImageFolder, seen: set[bytes]) -> Figure | None:
    holds_images = any(region.area.intersects(image["bbox"]) for image in sheet.get_image_info())
    data = picture(sheet, region.area, "jpeg" if holds_images else "png")
    fingerprint = hashlib.sha256(data).digest()
    if fingerprint in seen:
        return None
    seen.add(fingerprint)
    figure = folder.add(data, f"page{sheet.number + 1}")
    figure.reading = list(region.lines)
    figure.is_read = bool(region.lines) and not holds_images
    return figure


def render(sheet: pymupdf.Page, area: pymupdf.Rect, folder: ImageFolder, kind: Kind) -> Figure:
    figure = folder.add(picture(sheet, area, "jpeg"), f"page{sheet.number + 1}")
    figure.kind = kind
    return figure


def picture(sheet: pymupdf.Page, area: pymupdf.Rect, form: str) -> bytes:
    scale = min(RENDER_DPI / 72, RENDER_MAX_LONG_SIDE / max(area.width, area.height))
    return sheet.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=area).tobytes(form, jpg_quality=RENDER_QUALITY)


def read_links(sheet: pymupdf.Page) -> list[Link]:
    urls = [(annotation.get("uri") or "").strip() for annotation in sheet.get_links()]
    return [Link("", url) for url in dict.fromkeys(filter(None, urls))]


def read_notes(sheet: pymupdf.Page) -> list[str]:
    words = sheet.get_text("words")
    notes = []
    for annotation in sheet.annots() or ():
        kind = annotation.type[1]
        comment = " ".join(annotation.info.get("content", "").split())
        if kind in MARKED_TEXT:
            corners = annotation.vertices or []
            strips = [pymupdf.Quad(corners[start:start + 4]).rect for start in range(0, len(corners), 4)]
            marked = " ".join(
                word[4] for word in words
                if any(pymupdf.Point((word[0] + word[2]) / 2, (word[1] + word[3]) / 2) in strip for strip in strips)
            )
            if marked or comment:
                notes.append(f"- {MARKED_TEXT[kind]}: “{marked}”" + (f" Note: {comment}" if comment else ""))
        elif kind in WRITTEN_NOTES and comment:
            notes.append(f"- Note: {comment}")
    return notes


def declared_title(pdf: pymupdf.Document) -> str:
    title = ((pdf.metadata or {}).get("title") or "").strip()
    is_real = (
        3 <= len(title) <= 200
        and title.lower() not in DEFAULT_TITLES
        and not FILENAME_TITLE.fullmatch(title)
    )
    return title if is_real else ""
