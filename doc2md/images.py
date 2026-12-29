import base64
import binascii
import hashlib
import io
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote

from PIL import Image

from .model import Figure, Page

IMAGE_REFERENCE = re.compile(
    r"!\[([^\]]*)\]\((data:[^)\s]+|(?:[^()\n]|\([^()\n]*\))+?)(?:\s+\"[^\"]*\")?\)"
)
REMOTE = re.compile(r"(?:https?:)?//", re.IGNORECASE)
DATA_URI = re.compile(r"data:image/[^;,]+;base64,(.+)", re.DOTALL)

Resolve = Callable[[str], bytes | None]


@dataclass
class ImageFolder:
    path: Path
    linked: bool = True
    unread: list[str] = field(default_factory=list)

    def add(self, data: bytes, label: str = "image", alt: str = "") -> Figure | None:
        try:
            with Image.open(io.BytesIO(data)) as image:
                extension = image.format.lower()
        except (OSError, Image.DecompressionBombError):
            return None
        name = f"{label}-{hashlib.sha256(data).hexdigest()[:8]}.{extension}"
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / name).write_bytes(data)
        href = f"{quote(self.path.name)}/{name}" if self.linked else ""
        return Figure(path=self.path / name, href=href, alt=alt or label)


def from_data_uri(reference: str) -> bytes | None:
    match = DATA_URI.match(reference)
    if not match:
        return None
    try:
        return base64.b64decode(match.group(1))
    except binascii.Error:
        return None


def from_archive(archive: zipfile.ZipFile) -> Resolve:
    names = archive.namelist()

    def resolve(reference: str) -> bytes | None:
        parts = [part for part in PurePosixPath(unquote(reference)).parts if part not in ("..", "/")]
        for tail in (parts, parts[-1:]):
            matches = [name for name in names if tail and list(PurePosixPath(name).parts[-len(tail):]) == tail]
            if matches:
                return archive.read(matches[0]) if len(matches) == 1 else None
        return None

    return resolve


def from_folder(folder: Path) -> Resolve:
    root = folder.resolve()

    def resolve(reference: str) -> bytes | None:
        target = (root / unquote(reference)).resolve()
        return target.read_bytes() if target.is_relative_to(root) and target.is_file() else None

    return resolve


def adopt_images(markdown: str, folder: ImageFolder, resolve: Resolve) -> Page:
    figures: dict[str, Figure] = {}

    def adopt(match: re.Match) -> str:
        alt, reference = match.groups()
        data = from_data_uri(reference)
        if data is None and not reference.startswith("data:"):
            data = resolve(reference)
        figure = folder.add(data, alt=alt) if data else None
        if figure is None:
            if not REMOTE.match(reference):
                folder.unread.append(alt if reference.startswith("data:") else reference)
            return alt if reference.startswith("data:") else match.group()
        figures.setdefault(figure.href, figure)
        return f"![{alt}]({figure.href})"

    text = IMAGE_REFERENCE.sub(adopt, markdown)
    return Page(text=text, figures=list(figures.values()))
