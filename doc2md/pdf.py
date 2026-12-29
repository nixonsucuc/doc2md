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

ORIGINAL_MIN_COVER = 0.9
GARBLED_MIN_SHARE = 0.05
STAMP_MAX_WORDS = 30
DRAWN_MAX_IMAGE_COVER = 0.5
UNKNOWN_CHARACTER = "\N{REPLACEMENT CHARACTER}"
LEADER_DOTS = re.compile(rf"(?<=[\w),.:])\s*{UNKNOWN_CHARACTER}[{UNKNOWN_CHARACTER}\s]{{2,}}(?=[|\d$(–—-])")

MARKED_TEXT = {"Highlight": "Highlighted", "Underline": "Underlined", "Squiggly": "Underlined", "StrikeOut": "Crossed out"}
STICKY_NOTE = "Text"
DEFAULT_TITLES = {"untitled", "document", "microsoft word document", "pdf document"}
FILENAME_TITLE = re.compile(r".*\.(pdf|docx?|indd|ai|qxd)|[\d\s.\-_]+", re.IGNORECASE)


class UnreadablePdf(Exception):
    pass


@dataclass
class Findings:
    garbled: list[int] = field(default_factory=list)
    hidden: list[int] = field(default_factory=list)
    doubtful: list[int] = field(default_factory=list)
    unchecked: list[int] = field(default_factory=list)
    crowded: list[int] = field(default_factory=list)
    backgrounds: list[int] = field(default_factory=list)

    def warnings(self) -> Iterator[str]:
        if self.garbled:
            yield f"Read {numbered('page', self.garbled)} as a scan because the embedded text was unreadable"
        if self.hidden:
            yield f"Left out text that cannot be seen on {numbered('page', self.hidden)}"
        if self.backgrounds:
            yield f"Left out the picture behind the text on {numbered('page', self.backgrounds)}"
        if self.doubtful:
            yield (
                f"Two readings of {numbered('page', self.doubtful)} disagree. "
                "Check figures from there against the original"
            )
        if self.crowded:
            yield (
                f"A table on {numbered('page', self.crowded)} has several numbers in one cell, "
                "so rows or columns may have merged. Check it against the original"
            )
        if self.unchecked:
            yield f"Figures on {numbered('page', self.unchecked)} were read only once, because the second reading failed"


def read_pdf(path: Path, images: ImageFolder, scans: ImageFolder, as_scan: bool = False) -> Document:
    try:
        pdf = pymupdf.open(path, filetype="pdf")
    except pymupdf.FileDataError as error:
        raise UnreadablePdf("it is not a valid PDF. Check that it opens in another app.") from error
    with pdf:
        if pdf.needs_pass:
            raise UnreadablePdf("it is password-protected. Save an unlocked copy and try again.")
        if not len(pdf):
            raise UnreadablePdf("it has no pages.")
        document = Document(pages=[], title=declared_title(pdf))
        for sheet in pdf:
            regions.set_upright(sheet)
        links, notes = [read_links(sheet) for sheet in pdf], [read_notes(sheet) for sheet in pdf]
        entered = [read_entries(sheet) for sheet in pdf]
        unseen = [regions.erase_unseen_text(sheet) for sheet in pdf]
        try:
            layouts = regions.read(pdf)
        except Exception as error:
            document.warnings.append(f"Only plain text was read, without headings or tables: {error}")
            layouts = [[Region(Role.BODY, sheet.rect, sheet.get_text())] for sheet in pdf]
        findings, seen = Findings(), set()
        with SecondReader(path) as second_reader:
            for index, (sheet, layout) in enumerate(zip(pdf, layouts)):
                number = index + 1
                layout += regions.loose_pictures(sheet, layout)
                page = Page(links=links[index], reader_notes=notes[index], unit=Unit.PAGE)
                document.pages.append(page)
                garbled = is_garbled(layout)
                if garbled and not as_scan:
                    findings.garbled.append(number)
                if as_scan or garbled or is_scanned(sheet, layout):
                    page.facsimile = render(sheet, sheet.rect, scans, Kind.SCAN)
                    continue
                if unseen[index]:
                    findings.hidden.append(number)
                if has_background(sheet):
                    findings.backgrounds.append(number)
                if is_drawn_as_diagram(sheet, layout):
                    page.facsimile = render(sheet, sheet.rect, images, Kind.DIAGRAM)
                    page.facsimile.is_pasted = bool(sheet.get_image_info())
                compose(page, sheet, layout, images, seen)
                if any(region.is_crowded for region in layout):
                    findings.crowded.append(number)
                verdict = second_reader.disputed(index, layout, f"{unseen[index]}\n{entered[index]}")
                if verdict is None:
                    findings.unchecked.append(number)
                elif verdict:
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
    text = "".join(LEADER_DOTS.sub("", "\n".join(region.text for region in layout)).split())
    return bool(text) and text.count(UNKNOWN_CHARACTER) / len(text) >= GARBLED_MIN_SHARE


def is_scanned(sheet: pymupdf.Page, layout: list[Region]) -> bool:
    words = sum(len(region.text.split()) for region in layout)
    if words:
        return words <= STAMP_MAX_WORDS and has_background(sheet)
    return bool(sheet.get_image_info() or sheet.get_cdrawings())


def has_background(sheet: pymupdf.Page) -> bool:
    return any(regions.is_background(sheet, pymupdf.Rect(image["bbox"])) for image in sheet.get_image_info())


def is_drawn_as_diagram(sheet: pymupdf.Page, layout: list[Region]) -> bool:
    lengths = [len(line.text) for region in layout if region.role is Role.BODY for line in region.lines]
    return (
        len(lengths) >= DIAGRAM_MIN_LINES
        and statistics.mean(lengths) <= DIAGRAM_MAX_LINE_LENGTH
        and len(sheet.get_images()) <= DIAGRAM_MAX_IMAGES
        and len(sheet.get_cdrawings()) >= DIAGRAM_MIN_DRAWINGS
    )


def cut_out(sheet: pymupdf.Page, region: Region, folder: ImageFolder, seen: set[bytes]) -> Figure | None:
    placed = [image for image in sheet.get_image_info(xrefs=True) if region.area.intersects(image["bbox"])]
    data, label = original(sheet, region, placed), f"page{sheet.number + 1}"
    figure = folder.add(data, label) if data else None
    if figure is None:
        data = picture(sheet, region.area, "jpeg" if placed else "png")
        figure = folder.add(data, label)
    fingerprint = hashlib.sha256(data).digest()
    if fingerprint in seen and not region.lines:
        return None
    seen.add(fingerprint)
    figure.reading = list(region.lines)
    figure.is_pasted = bool(placed)
    covered = sum(abs(pymupdf.Rect(image["bbox"]) & region.area) for image in placed)
    figure.is_read = bool(region.lines) and covered < DRAWN_MAX_IMAGE_COVER * abs(region.area)
    return figure


def original(sheet: pymupdf.Page, region: Region, placed: list[dict]) -> bytes:
    if region.image:
        return stored_image(sheet, region.image)
    if len(placed) != 1 or region.lines or not placed[0]["xref"]:
        return b""
    area, turn = pymupdf.Rect(placed[0]["bbox"]), placed[0]["transform"]
    if abs(area & region.area) < ORIGINAL_MIN_COVER * abs(region.area) or turn[0] <= 0 or turn[3] <= 0:
        return b""
    return b"" if sheet.parent.extract_image(placed[0]["xref"])["smask"] else stored_image(sheet, placed[0]["xref"])


def stored_image(sheet: pymupdf.Page, image: int) -> bytes:
    stored = pymupdf.Pixmap(sheet.parent, image)
    if stored.colorspace is None:
        return b""
    file = sheet.parent.extract_image(image)
    if file["ext"] in ("png", "jpeg") and stored.n - stored.alpha <= pymupdf.csRGB.n:
        return file["image"]
    return pymupdf.Pixmap(pymupdf.csRGB, stored).tobytes("jpeg", jpg_quality=RENDER_QUALITY)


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


def read_entries(sheet: pymupdf.Page) -> str:
    entries = [str(widget.field_value) for widget in sheet.widgets()]
    return "\n".join(entries + [annotation.info.get("content", "") for annotation in sheet.annots()])


def read_notes(sheet: pymupdf.Page) -> list[str]:
    words = sheet.get_text("words")
    notes = []
    for annotation in sheet.annots():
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
        elif kind == STICKY_NOTE and comment:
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
