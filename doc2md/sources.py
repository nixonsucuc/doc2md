import csv
import io
import mimetypes
import re
import sys
import tempfile
import zipfile
from collections.abc import Callable
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from functools import partial
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

from charset_normalizer import from_bytes
from olefile import OleFileIO

from . import macos, word
from .images import ImageFolder, adopt_images, from_archive, from_folder
from .html_tables import square_tables
from .layout import render_table
from .model import Document, Page, Table, Unit
from .pdf import read_pdf
from .slides import with_list_marks
from .spreadsheet import read_spreadsheet

SLIDE_MARKER = re.compile(r"<!-- Slide number: \d+ -->\n?")
BLANK_HEADER = re.compile(r"^\|(?: +\|)+\n(\|(?: --- \|)+)\n(\|.*\|)$", re.MULTILINE)
TYPED_BULLET = re.compile(r"^[ \t]*•\s+", re.MULTILINE)
ADDRESS = re.compile(r"\]\([^)]*\)|https?://\S+")
WORD_LINK = re.compile(r'HYPERLINK +"([^"\s]+)"(?: *\\\\\w(?: +"[^"]*")?)* *')
OUTLOOK_NAMES = {"__substg1.0_3707001F": "utf-16-le", "__substg1.0_3707001E": "cp1252"}
OUTLOOK_DATA = "__substg1.0_37010102"
WESTERN = "cp1252"
WESTERN_MAX_ACCENTED = 0.3

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".avif"}
PACKAGES = {".docx", ".pptx", ".epub"}
SPREADSHEETS = {".xlsx", ".xlsm"}
DELIMITED = {".csv", ".tsv"}
PLAIN_TEXTS = {".txt", ".json", ".ipynb", ".xml", ".md"}
TEXTS = PLAIN_TEXTS | {".html", ".htm"}
SUPPORTED = IMAGES | PACKAGES | SPREADSHEETS | DELIMITED | TEXTS | macos.FORMATS | {".pdf", ".eml", ".msg", ".zip"}


def read_document(path: Path, images: ImageFolder, scans: ImageFolder, as_scan: bool = False) -> Document:
    if path.is_dir():
        return read_folder(path, images, scans)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return read_pdf(path, images, scans, as_scan)
    if suffix in IMAGES:
        return read_image(path.read_bytes(), path.stem, images)
    if suffix in macos.CAMERA:
        return read_image(macos.to_png(path), path.stem, images)
    if suffix in macos.WORD_PROCESSOR:
        return read_with_macos(path)
    if suffix in SPREADSHEETS:
        return read_spreadsheet(path, images)
    if suffix in DELIMITED:
        return read_delimited(path)
    if suffix == ".eml":
        return read_email(path, images, scans)
    if suffix == ".msg":
        return read_outlook(path, images, scans)

    if suffix == ".zip":
        return read_archive(path, images, scans)

    markdown = to_markdown(with_list_marks(path) if suffix == ".pptx" else path.read_bytes(), suffix)
    if suffix not in PACKAGES:
        return Document([adopt_images(markdown, images, from_folder(path.parent))])
    with zipfile.ZipFile(path) as package:
        resolve = from_archive(package)
        if suffix == ".docx":
            margins, warnings = word.margins(package)
            markdown = "\n\n".join(filter(None, [markdown, word.comments(package), margins]))
            return Document([adopt_images(markdown, images, resolve)], warnings=warnings)
        if suffix != ".pptx":
            return Document([adopt_images(markdown, images, resolve)])
        slides = [adopt_images(slide, images, resolve) for slide in SLIDE_MARKER.split(markdown)[1:]]
    for slide in slides:
        slide.unit = Unit.SLIDE
    return Document(slides)


Fetch = Callable[[], Path]


def read_archive(path: Path, images: ImageFolder, scans: ImageFolder) -> Document:
    with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory(prefix="doc2md-") as scratch:
        def fetch(entry: zipfile.ZipInfo) -> Path:
            member = Path(tempfile.mkdtemp(dir=scratch), PurePosixPath(entry.filename).name)
            member.write_bytes(archive.read(entry))
            return member

        entries = {entry.filename: partial(fetch, entry) for entry in archive.infolist() if not entry.is_dir()}
        return read_collection(entries, images, scans)


def read_folder(path: Path, images: ImageFolder, scans: ImageFolder) -> Document:
    files = sorted(file for file in path.rglob("*") if file.is_file())
    document = read_collection(
        {file.relative_to(path).as_posix(): partial(Path, file) for file in files}, images, scans
    )
    if not document.pages:
        raise ValueError("it holds no documents doc2md can read.")
    return document


def read_collection(entries: dict[str, Fetch], images: ImageFolder, scans: ImageFolder) -> Document:
    document = Document([])
    for filename, fetch in entries.items():
        name = PurePosixPath(filename)
        if "__MACOSX" in name.parts or any(part.startswith(".") for part in name.parts):
            continue
        if name.suffix.lower() not in SUPPORTED:
            document.warnings.append(f"{filename}: skipped because the format is not supported")
            continue
        try:
            content = read_document(fetch(), images, scans)
        except Exception as error:
            document.warnings.append(f"{filename}: could not read ({error})")
            continue
        for page in content.pages:
            page.file = f"{filename}/{page.file}" if page.file else filename
        document.pages += content.pages
        document.warnings += [f"{filename}: {warning}" for warning in content.warnings]
    return document


def to_markdown(data: bytes, suffix: str) -> str:
    sys.modules.setdefault("magika", SimpleNamespace(Magika=TrustsTheExtension))
    from markitdown import MarkItDown, StreamInfo
    from markitdown.converters._markdownify import _CustomMarkdownify

    _CustomMarkdownify.convert_soup = convert_squared_soup

    if suffix in PLAIN_TEXTS:
        data = decode(data).encode("utf-8")
    markdown = MarkItDown().convert_stream(
        io.BytesIO(data),
        stream_info=StreamInfo(
            extension=suffix,
            mimetype="text/xml" if suffix == ".xml" else None,
            charset="utf-8" if suffix in PLAIN_TEXTS else None,
        ),
        keep_data_uris=True,
    ).text_content
    return BLANK_HEADER.sub(r"\2\n\1", markdown)


def convert_squared_soup(converter, soup) -> str:
    from markdownify import MarkdownConverter

    square_tables(soup)
    return MarkdownConverter.convert_soup(converter, soup)


class TrustsTheExtension:
    def identify_stream(self, stream: io.BytesIO) -> SimpleNamespace:
        return SimpleNamespace(status="unknown")


def decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        accented = sum(byte > 0x7F for byte in data) / len(data)
        guess = from_bytes(data).best() if accented > WESTERN_MAX_ACCENTED else None
        return str(guess) if guess else data.decode(WESTERN, "replace")


def read_delimited(path: Path) -> Document:
    text = decode(path.read_bytes())
    header = text.partition("\n")[0]
    delimiter = max(("\t", ",", ";"), key=header.count)
    rows = tuple(tuple(row) for row in csv.reader(io.StringIO(text), delimiter=delimiter) if row)
    return Document([Page(text=render_table(Table(rows)) if rows else "")])


def read_with_macos(path: Path) -> Document:
    text = TYPED_BULLET.sub("* ", to_markdown(macos.to_html(path), ".html"))
    text = WORD_LINK.sub(lambda link: f"<{link[1].replace(chr(92), '')}> ", text)
    document = Document([Page(text=text)])
    if macos.HOLDS_PICTURES.search(path.read_bytes()):
        document.warnings.append(f"Pictures in {path.suffix} files are not read. Export it as PDF or DOCX to keep them.")
    return document


def read_image(data: bytes, name: str, images: ImageFolder) -> Document:
    figure = images.add(data, alt=name)
    if figure is None:
        raise ValueError("it is not a readable image. Check that it opens in another app.")
    return Document([Page(facsimile=figure)], title=name)


def read_email(path: Path, images: ImageFolder, scans: ImageFolder) -> Document:
    message: EmailMessage = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    pictures = [part for part in message.walk() if part.get_content_maintype() == "image"]
    by_content_id = {
        f"cid:{part['Content-ID'].strip('<> ')}": part for part in pictures if part["Content-ID"]
    }
    placed: list[EmailMessage] = []

    def resolve(reference: str) -> bytes | None:
        part = by_content_id.get(reference)
        if part is None:
            return None
        placed.append(part)
        return part.get_payload(decode=True)

    body, parts = sort_parts(message)
    page = adopt_images("\n\n".join(body), images, resolve)
    for part in pictures:
        if part in placed:
            continue
        name = part.get_filename() or "inline image"
        figure = images.add(part.get_payload(decode=True), alt=name)
        if figure is None:
            images.unread.append(name)
        elif all(figure.path != other.path for other in page.figures):
            page.figures.append(figure)

    headers = [f"**{name}:** {message[name]}" for name in ("From", "To", "Cc", "Date") if message[name]]
    attachments = [
        (part.get_filename() or unnamed(part), content_of(part))
        for part in parts if part.get_content_maintype() != "image"
    ]
    names = [
        part.get_filename() for part in parts
        if part.get_filename() and (part.is_attachment() or part not in placed)
    ]
    if names:
        headers.append(f"**Attachments:** {', '.join(names)}")
    subject = f"# {message['Subject']}" if message["Subject"] else ""
    page.text = "\n\n".join(filter(None, [subject, "  \n".join(headers), page.text]))
    return with_attachments(Document([page], title=path.stem), attachments, images, scans)


def content_of(part: EmailMessage) -> bytes:
    if part.get_content_type() == "message/rfc822":
        return part.get_payload(0).as_bytes()
    return part.get_payload(decode=True) or b""


def read_outlook(path: Path, images: ImageFolder, scans: ImageFolder) -> Document:
    message = Document([Page(text=to_markdown(path.read_bytes(), ".msg"))], title=path.stem)
    with OleFileIO(path) as container:
        folders = sorted({entry[0] for entry in container.listdir() if entry[0].startswith("__attach")})
        attachments = []
        for number, folder in enumerate(folders, 1):
            data = f"{folder}/{OUTLOOK_DATA}"
            title = next(
                (container.openstream(f"{folder}/{name}").read().decode(encoding, "replace")
                 for name, encoding in OUTLOOK_NAMES.items() if container.exists(f"{folder}/{name}")),
                f"attachment {number}",
            )
            if container.exists(data):
                attachments.append((title, container.openstream(data).read()))
            else:
                message.warnings.append(f"{title}: could not read this attachment")
    return with_attachments(message, attachments, images, scans)


def with_attachments(
    message: Document, attachments: list[tuple[str, bytes]], images: ImageFolder, scans: ImageFolder
) -> Document:
    with tempfile.TemporaryDirectory(prefix="doc2md-") as scratch:
        entries: dict[str, Fetch] = {}
        for name, data in attachments:
            file = Path(tempfile.mkdtemp(dir=scratch), PurePosixPath(name).name)
            file.write_bytes(data)
            entries[f"{len(entries) + 1}. {name}" if name in entries else name] = partial(Path, file)
        attached = read_collection(entries, images, scans)
    message.pages += attached.pages
    message.warnings += attached.warnings
    return message


def unnamed(part: EmailMessage) -> str:
    if part.get_content_type() == "message/rfc822":
        return "attached message.eml"
    return f"unnamed attachment{mimetypes.guess_extension(part.get_content_type()) or ''}"


def sort_parts(part: EmailMessage) -> tuple[list[str], list[EmailMessage]]:
    if part.get_content_maintype() == "multipart":
        children = list(part.iter_parts())
        is_alternative = part.get_content_subtype() == "alternative"
        if is_alternative:
            children.sort(key=lambda child: child.get_content_type() != "text/plain")
        texts: list[str] = []
        attachments: list[EmailMessage] = []
        for child in children:
            found, others = sort_parts(child)
            attachments += others
            if not is_alternative or not texts or says_more("\n".join(found), "\n".join(texts)):
                texts += found
        return texts, attachments
    kind = part.get_content_type()
    if kind not in ("text/plain", "text/html") or part.is_attachment() or part.get_filename():
        return [], [part]
    try:
        content = part.get_content()
    except LookupError:
        content = decode(part.get_payload(decode=True) or b"")
    if kind == "text/html":
        content = to_markdown(content.encode("utf-8"), ".html")
    return [content.strip()] if content.strip() else [], []


def says_more(candidate: str, kept: str) -> bool:
    def words(text: str) -> set[str]:
        return set(re.findall(r"\w+", ADDRESS.sub(" ", text).lower()))

    new = words(candidate)
    return len(new - words(kept)) > len(new) / 2
