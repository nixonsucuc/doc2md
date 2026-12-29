import io
import re
import tempfile
import zipfile
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path, PurePosixPath

from .images import ImageFolder, adopt_images, from_archive, from_folder
from .model import Document, Page, Unit
from .pdf import read_pdf

SLIDE_MARKER = re.compile(r"<!-- Slide number: \d+ -->\n?")

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif"}
PACKAGES = {".docx", ".pptx", ".epub"}
TEXTS = {".html", ".htm", ".csv", ".txt", ".json", ".ipynb", ".msg", ".xml", ".md"}
SUPPORTED = IMAGES | PACKAGES | TEXTS | {".pdf", ".eml", ".zip"}


def read_document(path: Path, images: ImageFolder, scans: ImageFolder) -> Document:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return read_pdf(path, images, scans)
    if suffix in IMAGES:
        return read_image(path, images)
    if suffix == ".eml":
        return read_email(path, images)

    if suffix == ".zip":
        return read_archive(path, images, scans)

    markdown = to_markdown(path.read_bytes(), suffix)
    if suffix not in PACKAGES:
        return Document([adopt_images(markdown, images, from_folder(path.parent))])
    with zipfile.ZipFile(path) as package:
        resolve = from_archive(package)
        if suffix != ".pptx":
            return Document([adopt_images(markdown, images, resolve)])
        slides = [adopt_images(slide, images, resolve) for slide in SLIDE_MARKER.split(markdown)[1:]]
    for slide in slides:
        slide.unit = Unit.SLIDE
    return Document(slides)


def read_archive(path: Path, images: ImageFolder, scans: ImageFolder) -> Document:
    document = Document([])
    with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory(prefix="doc2md-") as scratch:
        for index, entry in enumerate(archive.infolist()):
            name = PurePosixPath(entry.filename)
            if entry.is_dir() or name.name.startswith(".") or "__MACOSX" in name.parts:
                continue
            if name.suffix.lower() not in SUPPORTED:
                document.warnings.append(f"{entry.filename}: skipped because the format is not supported")
                continue
            member = Path(scratch, str(index), name.name)
            member.parent.mkdir()
            try:
                member.write_bytes(archive.read(entry))
                content = read_document(member, images, scans)
            except Exception as error:
                document.warnings.append(f"{entry.filename}: could not read ({error})")
                continue
            for page in content.pages:
                page.file = f"{entry.filename}/{page.file}" if page.file else entry.filename
            document.pages += content.pages
            document.warnings += [f"{entry.filename}: {warning}" for warning in content.warnings]
    return document


def to_markdown(data: bytes, suffix: str) -> str:
    from markitdown import MarkItDown

    return MarkItDown().convert_stream(
        io.BytesIO(data), file_extension=suffix, keep_data_uris=True
    ).text_content


def read_image(path: Path, images: ImageFolder) -> Document:
    figure = images.add(path.read_bytes(), alt=path.stem)
    if figure is None:
        raise ValueError("it is not a readable image. Check that it opens in another app.")
    return Document([Page(facsimile=figure)], title=path.stem)


def read_email(path: Path, images: ImageFolder) -> Document:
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

    page = adopt_images(email_body(message), images, resolve)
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
    attachments = [part.get_filename() for part in message.iter_attachments() if part.get_filename()]
    if attachments:
        headers.append(f"**Attachments:** {', '.join(attachments)}")
    subject = f"# {message['Subject']}" if message["Subject"] else ""
    page.text = "\n\n".join(filter(None, [subject, "  \n".join(headers), page.text]))
    return Document([page], title=path.stem)


def email_body(message: EmailMessage) -> str:
    body = message.get_body(preferencelist=("plain", "html"))
    if body is None:
        return ""
    content = body.get_content()
    if body.get_content_type() == "text/html":
        content = to_markdown(content.encode("utf-8"), ".html")
    return content.strip()
