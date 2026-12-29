import re
import shutil
import subprocess
import tempfile
from pathlib import Path

WORD_PROCESSOR = {".rtf", ".doc", ".odt", ".webarchive"}
CAMERA = {".heic", ".heif"}
FORMATS = WORD_PROCESSOR | CAMERA
HOLDS_PICTURES = re.compile(rb"\\pict\b|Pictures/|\x89PNG|\xff\xd8\xff|image/(?:png|jpeg|gif|webp)")
TIMEOUT_SECONDS = 120


def to_html(path: Path) -> bytes:
    return run("textutil", "-convert", "html", "-encoding", "UTF-8", "-stdout", str(path))


def to_png(path: Path) -> bytes:
    with tempfile.TemporaryDirectory(prefix="doc2md-") as scratch:
        converted = Path(scratch, "image.png")
        run("sips", "-s", "format", "png", str(path), "--out", str(converted))
        if not converted.is_file():
            raise ValueError("it is not a readable image. Check that it opens in another app.")
        return converted.read_bytes()


def run(tool: str, *arguments: str) -> bytes:
    if shutil.which(tool) is None:
        raise ValueError("this format needs macOS. Export it as PDF or DOCX.")
    process = subprocess.run([tool, *arguments], capture_output=True, timeout=TIMEOUT_SECONDS)
    if process.returncode:
        raise ValueError("macOS could not open it. Check that it opens in another app.")
    return process.stdout
