import logging
import re
import statistics
from pathlib import Path

import fitz

from .images import ImageFolder
from .model import Document, Figure, Kind, Link, Page, Unit

logger = logging.getLogger("doc2md")

RENDER_DPI = 200
RENDER_MAX_LONG_SIDE = 2600
RENDER_QUALITY = 85

DIAGRAM_MIN_DRAWINGS = 20
DIAGRAM_MIN_LINES = 8
DIAGRAM_MAX_LINE_LENGTH = 20.0
DIAGRAM_MAX_IMAGES = 2

ANCHOR_MAX_LENGTH = 80
ANCHOR_MAX_STRAY_LETTERS = 1

DEFAULT_TITLES = {"untitled", "document", "microsoft word document", "pdf document"}
FILENAME_TITLE = re.compile(r".*\.(pdf|docx?|indd|ai|qxd)|[\d\s.\-_]+", re.IGNORECASE)


class UnreadablePdf(Exception):
    pass


def read_pdf(path: Path, images: ImageFolder, scans: ImageFolder) -> Document:
    try:
        pdf = fitz.open(path, filetype="pdf")
    except fitz.FileDataError as error:
        raise UnreadablePdf("not a readable PDF") from error
    with pdf:
        if pdf.needs_pass:
            raise UnreadablePdf("the PDF is password-protected")
        document = Document(pages=[], title=declared_title(pdf))
        extracted_images: set[int] = set()
        for sheet, (text, ocr_reason) in zip(pdf, extract_text(path, pdf)):
            page = Page(text=text, links=read_links(sheet), unit=Unit.PAGE)
            if ocr_reason:
                page.facsimile = render(sheet, scans, Kind.SCAN)
            elif is_drawn_as_diagram(sheet):
                page.facsimile = render(sheet, images, Kind.DIAGRAM)
            else:
                page.figures = embedded_images(pdf, sheet, images, extracted_images)
            if ocr_reason == "suspected_garbled_text":
                document.warnings.append(
                    f"page {sheet.number + 1} has a broken font encoding, so it was read by OCR"
                )
            document.pages.append(page)
    return document


def extract_text(path: Path, pdf: fitz.Document) -> list[tuple[str, str]]:
    try:
        import pdf_inspector

        extracted = pdf_inspector.extract_pages_markdown(str(path)).pages
        by_index = {page.page: page for page in extracted}
        return [
            (page.markdown or "", (page.ocr_reason or "scanned") if page.needs_ocr else "")
            for page in (by_index[index] for index in range(len(pdf)))
        ]
    except Exception as error:
        logger.warning(f"pdf-inspector failed ({error}); headings and tables will be lost")
        texts = [sheet.get_text() for sheet in pdf]
        return [(text, "" if text.strip() else "scanned") for text in texts]


def render(sheet: fitz.Page, folder: ImageFolder, kind: Kind) -> Figure:
    long_side = max(sheet.rect.width, sheet.rect.height)
    zoom = min(RENDER_DPI / 72, RENDER_MAX_LONG_SIDE / long_side)
    pixels = sheet.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    label = f"page{sheet.number + 1}"
    figure = folder.add(pixels.tobytes("jpeg", jpg_quality=RENDER_QUALITY), label)
    figure.kind = kind
    return figure


def is_drawn_as_diagram(sheet: fitz.Page) -> bool:
    if len(sheet.get_images()) > DIAGRAM_MAX_IMAGES:
        return False
    lines = [line.strip() for line in sheet.get_text().splitlines() if line.strip()]
    return (
        len(lines) >= DIAGRAM_MIN_LINES
        and statistics.mean(map(len, lines)) <= DIAGRAM_MAX_LINE_LENGTH
        and len(sheet.get_drawings()) >= DIAGRAM_MIN_DRAWINGS
    )


def embedded_images(
    pdf: fitz.Document, sheet: fitz.Page, folder: ImageFolder, seen: set[int]
) -> list[Figure]:
    references = {image[0] for image in sheet.get_images(full=True)} - seen
    seen |= references
    figures = []
    for reference in sorted(references):
        extracted = pdf.extract_image(reference)
        figure = extracted and folder.add(extracted["image"], f"page{sheet.number + 1}")
        if figure:
            figures.append(figure)
    return figures


def read_links(sheet: fitz.Page) -> list[Link]:
    links = {}
    for annotation in sheet.get_links():
        url = (annotation.get("uri") or "").strip()
        if url and url not in links:
            under_link = " ".join(sheet.get_text("text", clip=annotation["from"]).split())
            links[url] = Link(under_link if reads_as_anchor(under_link) else "", url)
    return list(links.values())


def reads_as_anchor(text: str) -> bool:
    stray = [word for word in text.split() if len(word) == 1 and word.lower() not in "ai"]
    return len(text) <= ANCHOR_MAX_LENGTH and len(stray) <= ANCHOR_MAX_STRAY_LETTERS


def declared_title(pdf: fitz.Document) -> str:
    title = ((pdf.metadata or {}).get("title") or "").strip()
    is_real = (
        3 <= len(title) <= 200
        and title.lower() not in DEFAULT_TITLES
        and not FILENAME_TITLE.fullmatch(title)
    )
    return title if is_real else ""
