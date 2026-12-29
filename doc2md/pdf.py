import ctypes
import hashlib
import io
import logging
import math
import re
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image

from .images import ImageFolder
from .model import Document, Figure, Kind, Line, Link, Page, Unit

logging.getLogger("pypdfium2").setLevel(logging.ERROR)

RENDER_DPI = 200
RENDER_MAX_LONG_SIDE = 2600
RENDER_QUALITY = 85

DIAGRAM_MIN_DRAWINGS = 20
DIAGRAM_MIN_LINES = 8
DIAGRAM_MAX_LINE_LENGTH = 20.0
DIAGRAM_MAX_IMAGES = 2

PAGE_GRID = 1_000_000
NESTING = 5
PDFIUM_HYPHEN = "\x02"

ANCHOR_MAX_LENGTH = 80
ANCHOR_MAX_STRAY_LETTERS = 1

MARKED_TEXT = {
    raw.FPDF_ANNOT_HIGHLIGHT: "Highlighted", raw.FPDF_ANNOT_UNDERLINE: "Underlined",
    raw.FPDF_ANNOT_SQUIGGLY: "Underlined", raw.FPDF_ANNOT_STRIKEOUT: "Crossed out",
}
WRITTEN_NOTES = {raw.FPDF_ANNOT_TEXT, raw.FPDF_ANNOT_FREETEXT}
DEFAULT_TITLES = {"untitled", "document", "microsoft word document", "pdf document"}
FILENAME_TITLE = re.compile(r".*\.(pdf|docx?|indd|ai|qxd)|[\d\s.\-_]+", re.IGNORECASE)


class UnreadablePdf(Exception):
    pass


class Box(NamedTuple):
    left: float
    bottom: float
    right: float
    top: float

    def around(self, other: "Box") -> "Box":
        return Box(
            min(self.left, other.left), min(self.bottom, other.bottom),
            max(self.right, other.right), max(self.top, other.top),
        )


@dataclass
class Run:
    text: str
    area: Box
    last: Box
    upright: bool

    def continues_with(self, box: Box, upright: bool) -> bool:
        across = min(self.last.right, box.right) - max(self.last.left, box.left)
        up = min(self.last.top, box.top) - max(self.last.bottom, box.bottom)
        along, beside = (across, up) if upright else (up, across)
        size = box.top - box.bottom if upright else box.right - box.left
        return upright == self.upright and beside > 0 and along > -size

    def extend(self, character: str, box: Box) -> None:
        self.text += character
        self.last = box
        self.area = self.area.around(box)


def read_pdf(path: Path, images: ImageFolder, scans: ImageFolder, as_scan: bool = False) -> Document:
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as error:
        if error.err_code == raw.FPDF_ERR_PASSWORD:
            raise UnreadablePdf("it is password-protected. Save an unlocked copy and try again.") from error
        raise UnreadablePdf("it is not a valid PDF. Check that it opens in another app.") from error
    with pdf:
        pdf.init_forms()
        document = Document(pages=[], title=declared_title(pdf))
        seen: set[bytes] = set()
        try:
            extracted = extract_markdown(path, len(pdf))
        except Exception as error:
            document.warnings.append(f"Only plain text was read, without headings or tables: {error}")
            extracted = extract_plain_text(pdf)
        for number, (sheet, (text, ocr_reason)) in enumerate(zip(pdf, extracted), 1):
            typed = sheet.get_textpage()
            page = Page(
                text=text, links=read_links(pdf, sheet, typed), lines=read_lines(sheet, typed),
                reader_notes=read_notes(sheet, typed), unit=Unit.PAGE,
            )
            if ocr_reason or as_scan:
                page.facsimile = render(sheet, number, scans, Kind.SCAN)
            elif is_drawn_as_diagram(sheet, page.lines):
                page.facsimile = render(sheet, number, images, Kind.DIAGRAM)
            else:
                page.figures = embedded_images(sheet, number, images, seen)
            if ocr_reason == "suspected_garbled_text":
                document.warnings.append(f"Read page {number} as a scan because its embedded text was unreadable")
            document.pages.append(page)
    return document


def extract_markdown(path: Path, page_count: int) -> list[tuple[str, str]]:
    import pdf_inspector

    by_index = {page.page: page for page in pdf_inspector.extract_pages_markdown(str(path)).pages}
    return [
        (page.markdown or "", (page.ocr_reason or "scanned") if page.needs_ocr else "")
        for page in (by_index[index] for index in range(page_count))
    ]


def extract_plain_text(pdf: pdfium.PdfDocument) -> list[tuple[str, str]]:
    texts = [
        sheet.get_textpage().get_text_bounded().replace("\r\n", "\n").replace(PDFIUM_HYPHEN, "-")
        for sheet in pdf
    ]
    return [(text, "" if text.strip() else "scanned") for text in texts]


def read_lines(sheet: pdfium.PdfPage, typed: pdfium.PdfTextPage) -> list[Line]:
    runs: list[Run] = []
    for index in range(typed.count_chars()):
        character = chr(raw.FPDFText_GetUnicode(typed, index)).replace(PDFIUM_HYPHEN, "-")
        if character.isspace():
            if runs:
                runs[-1].text += " "
            continue
        box = Box(*typed.get_charbox(index, loose=True))
        upright = abs(math.sin(raw.FPDFText_GetCharAngle(typed, index))) < 0.5
        if runs and runs[-1].continues_with(box, upright):
            runs[-1].extend(character, box)
        else:
            runs.append(Run(character, box, box, upright))
    return [placed(sheet, " ".join(run.text.split()), run.area) for run in runs]


def placed(sheet: pdfium.PdfPage, text: str, area: Box) -> Line:
    (x0, y0), (x1, y1) = on_page(sheet, area.left, area.bottom), on_page(sheet, area.right, area.top)
    return Line(text, min(x0, x1), 1 - max(y0, y1), abs(x1 - x0), abs(y1 - y0))


def on_page(sheet: pdfium.PdfPage, x: float, y: float) -> tuple[float, float]:
    across, down = ctypes.c_int(), ctypes.c_int()
    raw.FPDF_PageToDevice(sheet, 0, 0, PAGE_GRID, PAGE_GRID, 0, x, y, ctypes.byref(across), ctypes.byref(down))
    return across.value / PAGE_GRID, down.value / PAGE_GRID


def text_in(typed: pdfium.PdfTextPage, area: Box) -> str:
    return " ".join(typed.get_text_bounded(*area).replace(PDFIUM_HYPHEN, "-").split())


def render(sheet: pdfium.PdfPage, number: int, folder: ImageFolder, kind: Kind) -> Figure:
    scale = min(RENDER_DPI / 72, RENDER_MAX_LONG_SIDE / max(sheet.get_size()))
    picture = io.BytesIO()
    sheet.render(scale=scale).to_pil().convert("RGB").save(picture, "JPEG", quality=RENDER_QUALITY)
    figure = folder.add(picture.getvalue(), f"page{number}")
    figure.kind = kind
    return figure


def is_drawn_as_diagram(sheet: pdfium.PdfPage, lines: list[Line]) -> bool:
    kinds = [item.type for item in sheet.get_objects(max_depth=NESTING)]
    return (
        kinds.count(raw.FPDF_PAGEOBJ_IMAGE) <= DIAGRAM_MAX_IMAGES
        and kinds.count(raw.FPDF_PAGEOBJ_PATH) >= DIAGRAM_MIN_DRAWINGS
        and len(lines) >= DIAGRAM_MIN_LINES
        and statistics.mean(len(line.text) for line in lines) <= DIAGRAM_MAX_LINE_LENGTH
    )


def embedded_images(sheet: pdfium.PdfPage, number: int, folder: ImageFolder, seen: set[bytes]) -> list[Figure]:
    figures = []
    for item in sheet.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=NESTING):
        data = picture_file(item)
        fingerprint = hashlib.sha256(data).digest()
        if data and fingerprint in seen:
            continue
        seen.add(fingerprint)
        figure = folder.add(data, f"page{number}")
        if figure:
            figures.append(figure)
        else:
            folder.unread.append(f"page {number}")
    return figures


def picture_file(item: pdfium.PdfImage) -> bytes:
    original, picture = io.BytesIO(), io.BytesIO()
    try:
        item.extract(original)
        with Image.open(original) as image:
            if image.format != "TIFF":
                return original.getvalue()
            image.convert("RGB").save(picture, "PNG")
    except (pdfium.PdfiumError, OSError, ValueError, Image.DecompressionBombError):
        return b""
    return picture.getvalue()


def read_links(pdf: pdfium.PdfDocument, sheet: pdfium.PdfPage, typed: pdfium.PdfTextPage) -> list[Link]:
    links: dict[str, Link] = {}
    position, link, area = ctypes.c_int(0), raw.FPDF_LINK(), raw.FS_RECTF()
    while raw.FPDFLink_Enumerate(sheet, ctypes.byref(position), ctypes.byref(link)):
        url = address(pdf, link)
        if url and url not in links and raw.FPDFLink_GetAnnotRect(link, ctypes.byref(area)):
            inset = (area.top - area.bottom) / 5
            under_link = text_in(typed, Box(area.left, area.bottom + inset, area.right, area.top - inset))
            links[url] = Link(under_link if reads_as_anchor(under_link) else "", url)
    return list(links.values())


def address(pdf: pdfium.PdfDocument, link: raw.FPDF_LINK) -> str:
    action = raw.FPDFLink_GetAction(link)
    if not action or raw.FPDFAction_GetType(action) != raw.PDFACTION_URI:
        return ""
    buffer = ctypes.create_string_buffer(raw.FPDFAction_GetURIPath(pdf, action, None, 0))
    raw.FPDFAction_GetURIPath(pdf, action, buffer, len(buffer))
    return buffer.value.decode("utf-8", "replace").strip()


def read_notes(sheet: pdfium.PdfPage, typed: pdfium.PdfTextPage) -> list[str]:
    notes = []
    for index in range(raw.FPDFPage_GetAnnotCount(sheet)):
        annotation = raw.FPDFPage_GetAnnot(sheet, index)
        kind, comment = raw.FPDFAnnot_GetSubtype(annotation), comment_of(annotation)
        if kind in MARKED_TEXT:
            marked = " ".join(text_in(typed, strip) for strip in strips(annotation)).strip()
            if marked or comment:
                notes.append(f"- {MARKED_TEXT[kind]}: “{marked}”" + (f" Note: {comment}" if comment else ""))
        elif kind in WRITTEN_NOTES and comment:
            notes.append(f"- Note: {comment}")
        raw.FPDFPage_CloseAnnot(annotation)
    return notes


def comment_of(annotation: raw.FPDF_ANNOTATION) -> str:
    size = raw.FPDFAnnot_GetStringValue(annotation, b"Contents", None, 0)
    buffer = ctypes.create_string_buffer(size)
    raw.FPDFAnnot_GetStringValue(annotation, b"Contents", ctypes.cast(buffer, ctypes.POINTER(raw.FPDF_WCHAR)), size)
    return " ".join(buffer.raw.decode("utf-16-le", "replace").rstrip("\0").split())


def strips(annotation: raw.FPDF_ANNOTATION) -> list[Box]:
    found, quad = [], raw.FS_QUADPOINTSF()
    for index in range(raw.FPDFAnnot_CountAttachmentPoints(annotation)):
        if raw.FPDFAnnot_GetAttachmentPoints(annotation, index, ctypes.byref(quad)):
            across, up = (quad.x1, quad.x2, quad.x3, quad.x4), (quad.y1, quad.y2, quad.y3, quad.y4)
            inset = (max(up) - min(up)) / 4
            found.append(Box(min(across), min(up) + inset, max(across), max(up) - inset))
    return found


def reads_as_anchor(text: str) -> bool:
    stray = [word for word in text.split() if len(word) == 1 and word.lower() not in "ai"]
    return len(text) <= ANCHOR_MAX_LENGTH and len(stray) <= ANCHOR_MAX_STRAY_LETTERS


def declared_title(pdf: pdfium.PdfDocument) -> str:
    title = pdf.get_metadata_value("Title").strip()
    is_real = (
        3 <= len(title) <= 200
        and title.lower() not in DEFAULT_TITLES
        and not FILENAME_TITLE.fullmatch(title)
    )
    return title if is_real else ""
