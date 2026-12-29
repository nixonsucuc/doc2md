import io
import zipfile
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path

from .images import ImageFolder, adopt_images, from_archive, from_folder
from .model import Document, Page
from .pdf import read_pdf

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif"}
ARCHIVES = {".docx", ".pptx", ".epub", ".zip"}
TEXTS = {".html", ".htm", ".csv", ".txt", ".json", ".ipynb", ".msg", ".xml", ".md"}
SUPPORTED = IMAGES | ARCHIVES | TEXTS | {".pdf", ".eml"}


def read_document(path: Path, images: ImageFolder, scans: ImageFolder) -> Document:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return read_pdf(path, images, scans)
    if suffix in IMAGES:
        return read_image(path, images)
    if suffix == ".eml":
        return read_email(path, images)

    markdown = to_markdown(path.read_bytes(), suffix)
    if suffix in ARCHIVES:
        with zipfile.ZipFile(path) as archive:
            return Document([adopt_images(markdown, images, from_archive(archive))])
    return Document([adopt_images(markdown, images, from_folder(path.parent))])


def to_markdown(data: bytes, suffix: str) -> str:
    from markitdown import MarkItDown

    return MarkItDown().convert_stream(
        io.BytesIO(data), file_extension=suffix, keep_data_uris=True
    ).text_content


def read_image(path: Path, images: ImageFolder) -> Document:
    figure = images.add(path.read_bytes(), alt=path.stem)
    if figure is None:
        raise ValueError("not a readable image")
    return Document([Page(facsimile=figure)], title=path.stem)


def read_email(path: Path, images: ImageFolder) -> Document:
    message: EmailMessage = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    pictures = [part for part in message.walk() if part.get_content_maintype() == "image"]
    by_content_id = {
        f"cid:{part['Content-ID'].strip('<> ')}": part for part in pictures if part["Content-ID"]
    }

    def resolve(reference: str) -> bytes | None:
        part = by_content_id.get(reference)
        return part.get_payload(decode=True) if part else None

    page = adopt_images(email_body(message), images, resolve)
    placed = {figure.path for figure in page.figures}
    for part in pictures:
        figure = images.add(part.get_payload(decode=True), alt=part.get_filename() or "inline image")
        if figure and figure.path not in placed:
            page.figures.append(figure)

    headers = [f"**{name}:** {message[name]}" for name in ("From", "To", "Cc", "Date") if message[name]]
    attachments = [part.get_filename() for part in message.iter_attachments() if part.get_filename()]
    if attachments:
        headers.append(f"**Attachments:** {', '.join(attachments)}")
    page.text = "\n\n".join(filter(None, ["  \n".join(headers), page.text]))
    return Document([page], title=message["Subject"] or path.stem)


def email_body(message: EmailMessage) -> str:
    body = message.get_body(preferencelist=("plain", "html"))
    if body is None:
        return ""
    content = body.get_content()
    if body.get_content_type() == "text/html":
        content = to_markdown(content.encode("utf-8"), ".html")
    return content.strip()
