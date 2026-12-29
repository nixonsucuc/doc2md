import re
import statistics
from pathlib import Path

import pymupdf

from .images import ImageFolder
from .model import Document, Figure, Kind, Line, Link, Page, Unit

RENDER_DPI = 200
RENDER_MAX_LONG_SIDE = 2600
RENDER_QUALITY = 85

DIAGRAM_MIN_DRAWINGS = 20
DIAGRAM_MIN_LINES = 8
DIAGRAM_MAX_LINE_LENGTH = 20.0
DIAGRAM_MAX_IMAGES = 2

ANCHOR_MAX_LENGTH = 80
ANCHOR_MAX_STRAY_LETTERS = 1

MARKED_TEXT = {"Highlight": "Highlighted", "Underline": "Underlined", "Squiggly": "Underlined", "StrikeOut": "Crossed out"}
WRITTEN_NOTES = {"Text", "FreeText"}
DEFAULT_TITLES = {"untitled", "document", "microsoft word document", "pdf document"}
FILENAME_TITLE = re.compile(r".*\.(pdf|docx?|indd|ai|qxd)|[\d\s.\-_]+", re.IGNORECASE)


class UnreadablePdf(Exception):
    pass


def read_pdf(path: Path, images: ImageFolder, scans: ImageFolder, as_scan: bool = False) -> Document:
    try:
        pdf = pymupdf.open(path, filetype="pdf")
    except pymupdf.FileDataError as error:
        raise UnreadablePdf("it is not a valid PDF. Check that it opens in another app.") from error
    with pdf:
        if pdf.needs_pass:
            raise UnreadablePdf("it is password-protected. Save an unlocked copy and try again.")
        document = Document(pages=[], title=declared_title(pdf))
        extracted_images: set[int] = set()
        try:
            extracted = extract_markdown(path, len(pdf))
        except Exception as error:
            document.warnings.append(f"Only plain text was read, without headings or tables: {error}")
            extracted = extract_plain_text(pdf)
        for sheet, (text, ocr_reason) in zip(pdf, extracted):
            page = Page(
                text=text, links=read_links(sheet), lines=read_lines(sheet),
                reader_notes=read_notes(sheet), unit=Unit.PAGE,
            )
            if ocr_reason or as_scan:
                page.facsimile = render(sheet, scans, Kind.SCAN)
            elif is_drawn_as_diagram(sheet):
                page.facsimile = render(sheet, images, Kind.DIAGRAM)
            else:
                page.figures = embedded_images(pdf, sheet, images, extracted_images)
            if ocr_reason == "suspected_garbled_text":
                document.warnings.append(
                    f"Read page {sheet.number + 1} as a scan because its embedded text was unreadable"
                )
            document.pages.append(page)
    return document


def extract_markdown(path: Path, page_count: int) -> list[tuple[str, str]]:
    import pdf_inspector

    by_index = {page.page: page for page in pdf_inspector.extract_pages_markdown(str(path)).pages}
    return [
        (page.markdown or "", (page.ocr_reason or "scanned") if page.needs_ocr else "")
        for page in (by_index[index] for index in range(page_count))
    ]


def extract_plain_text(pdf: pymupdf.Document) -> list[tuple[str, str]]:
    texts = [sheet.get_text() for sheet in pdf]
    return [(text, "" if text.strip() else "scanned") for text in texts]


def read_lines(sheet: pymupdf.Page) -> list[Line]:
    width, height = sheet.rect.width, sheet.rect.height
    lines = []
    for block in sheet.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"]).strip()
            box = (pymupdf.Rect(line["bbox"]) * sheet.rotation_matrix).normalize()
            if text:
                lines.append(Line(text, box.x0 / width, 1 - box.y1 / height, box.width / width, box.height / height))
    return lines


def render(sheet: pymupdf.Page, folder: ImageFolder, kind: Kind) -> Figure:
    long_side = max(sheet.rect.width, sheet.rect.height)
    zoom = min(RENDER_DPI / 72, RENDER_MAX_LONG_SIDE / long_side)
    pixels = sheet.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    label = f"page{sheet.number + 1}"
    figure = folder.add(pixels.tobytes("jpeg", jpg_quality=RENDER_QUALITY), label)
    figure.kind = kind
    return figure


def is_drawn_as_diagram(sheet: pymupdf.Page) -> bool:
    if len(sheet.get_images()) > DIAGRAM_MAX_IMAGES:
        return False
    lines = [line.strip() for line in sheet.get_text().splitlines() if line.strip()]
    return (
        len(lines) >= DIAGRAM_MIN_LINES
        and statistics.mean(map(len, lines)) <= DIAGRAM_MAX_LINE_LENGTH
        and len(sheet.get_drawings()) >= DIAGRAM_MIN_DRAWINGS
    )


def embedded_images(
    pdf: pymupdf.Document, sheet: pymupdf.Page, folder: ImageFolder, seen: set[int]
) -> list[Figure]:
    references = {image[0] for image in sheet.get_images(full=True)} - seen
    seen |= references
    figures = []
    for reference in sorted(references):
        extracted = pdf.extract_image(reference)
        figure = extracted and folder.add(extracted["image"], f"page{sheet.number + 1}")
        if figure:
            figures.append(figure)
        else:
            folder.unread.append(f"page {sheet.number + 1}")
    return figures


def read_links(sheet: pymupdf.Page) -> list[Link]:
    links = {}
    for annotation in sheet.get_links():
        url = (annotation.get("uri") or "").strip()
        if url and url not in links:
            under_link = " ".join(sheet.get_text("text", clip=annotation["from"]).split())
            links[url] = Link(under_link if reads_as_anchor(under_link) else "", url)
    return list(links.values())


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


def reads_as_anchor(text: str) -> bool:
    stray = [word for word in text.split() if len(word) == 1 and word.lower() not in "ai"]
    return len(text) <= ANCHOR_MAX_LENGTH and len(stray) <= ANCHOR_MAX_STRAY_LETTERS


def declared_title(pdf: pymupdf.Document) -> str:
    title = ((pdf.metadata or {}).get("title") or "").strip()
    is_real = (
        3 <= len(title) <= 200
        and title.lower() not in DEFAULT_TITLES
        and not FILENAME_TITLE.fullmatch(title)
    )
    return title if is_real else ""
