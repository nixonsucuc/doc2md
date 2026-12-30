import io
import json
import logging
import os
import select
import shutil
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from pathlib import Path

from PIL import Image

from .model import Line, Reading, Table

logger = logging.getLogger("doc2md")

APPLE_VISION = Path(os.environ.get("DOC2MD_OCR") or Path.home() / ".local" / "bin" / "doc2md-ocr")
APPLE_VISION_TIMEOUT = 300
APPLE_VISION_PREPARATION_TIMEOUT = 1800
APPLE_VISION_USUAL_WAIT = 10
APPLE_VISION_BATCH = 16
APPLE_VISION_REST = 600
CYRILLIC_LANGUAGES = {"bul", "rus", "srp", "ukr"}
LATIN_LOOKALIKES = str.maketrans("АВЕЗКМНОРСТХаеорсух", "ABE3KMHOPCTXaeopcyx")
BROKEN_HYPHEN = {"\ufffe": "-"}
TESSERACT_TIMEOUT = 120
TESSERACT_MIN_SHORT_SIDE = 1000
TESSERACT_MAX_UPSCALE = 3

OnPreparing = Callable[[bool], None]


def ignore(preparing: bool) -> None:
    pass


class DidNotStart(Exception):
    pass


def read_images(
    paths: list[Path], engine: str, languages: str, state: Path,
    on_preparing: OnPreparing = ignore, on_not_starting: Callable[[], None] = lambda: None,
) -> dict[Path, Reading]:
    readings: dict[Path, Reading] = {}
    if has_apple_vision(engine) and is_resting(state):
        on_not_starting()
    elif has_apple_vision(engine):
        try:
            readings = read_twice_with_apple_vision(paths, languages, on_preparing, has_fallback=has_tesseract(engine))
        except DidNotStart:
            rest(state)
            on_not_starting()
    unread = [path for path in paths if not readings.get(path)]
    if unread and has_tesseract(engine):
        readings |= read_with_tesseract(unread, languages)
    return readings


def available(engine: str) -> bool:
    return has_apple_vision(engine) or has_tesseract(engine)


def has_apple_vision(engine: str) -> bool:
    return engine != "tesseract" and os.access(APPLE_VISION, os.X_OK)


def has_tesseract(engine: str) -> bool:
    return engine != "vision" and shutil.which("tesseract") is not None


def failure_mark(state: Path) -> Path:
    return state / "text-reader-failed"


def is_resting(state: Path) -> bool:
    try:
        failed_at = failure_mark(state).stat().st_mtime
        rebuilt_at = APPLE_VISION.stat().st_mtime
    except OSError:
        return False
    return rebuilt_at < failed_at and 0 <= time.time() - failed_at < APPLE_VISION_REST


def rest(state: Path) -> None:
    try:
        state.mkdir(parents=True, exist_ok=True)
        failure_mark(state).touch()
    except OSError as error:
        logger.warning(f"Could not remember that Apple Vision did not start ({error}).")


def read_twice_with_apple_vision(
    paths: list[Path], languages: str, on_preparing: OnPreparing, has_fallback: bool,
) -> dict[Path, Reading]:
    try:
        readings = read_with_apple_vision(paths, languages, on_preparing)
    except DidNotStart:
        if has_fallback:
            raise
        readings = read_with_apple_vision(paths, languages, on_preparing)
        if not readings:
            raise
        return readings
    refused = [path for path in paths if path not in readings]
    if refused:
        try:
            readings |= read_with_apple_vision(refused, languages, ignore)
        except DidNotStart:
            if not readings:
                raise
    return readings


def read_with_apple_vision(paths: list[Path], languages: str, on_preparing: OnPreparing) -> dict[Path, Reading]:
    readings = {}
    waits = []

    def announce(preparing: bool) -> None:
        waits.append(preparing)
        on_preparing(preparing)

    repairs = str.maketrans(BROKEN_HYPHEN)
    if not CYRILLIC_LANGUAGES & set(languages.split("+")):
        repairs |= LATIN_LOOKALIKES
    for start in range(0, len(paths), APPLE_VISION_BATCH):
        batch = paths[start:start + APPLE_VISION_BATCH]
        crashed = False
        try:
            process = run_apple_vision([languages, *batch], ignore if readings else announce)
            for output in process.stdout.splitlines():
                page = json.loads(output.translate(repairs))
                readings[batch[page["index"]]] = weave(page["lines"], page["tables"])
            for complaint in process.stderr.splitlines():
                logger.warning(f"Apple Vision: {complaint}")
            process.check_returncode()
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            logger.warning(f"Apple Vision could not run ({error}). Rebuild it with mac/build.sh.")
            crashed = True
        if waits and not readings:
            raise DidNotStart
        if crashed:
            break
        logger.info(f"  Read {start + len(batch)} of {len(paths)} images")
    return readings


def run_apple_vision(arguments: list[str | Path], on_preparing: OnPreparing) -> subprocess.CompletedProcess[str]:
    command = [APPLE_VISION, *arguments]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
        try:
            if not has_output(process, within=APPLE_VISION_USUAL_WAIT):
                on_preparing(True)
                has_output(process, within=APPLE_VISION_PREPARATION_TIMEOUT)
                on_preparing(False)
            output, complaints = process.communicate(timeout=APPLE_VISION_TIMEOUT)
        except BaseException:
            process.kill()
            raise
    return subprocess.CompletedProcess(command, process.returncode, output, complaints)


def has_output(process: subprocess.Popen, within: float) -> bool:
    return bool(select.select([process.stdout], [], [], within)[0])


def weave(lines: list[dict], tables: list[dict]) -> Reading:
    reading: Reading = []
    grids = [(table["box"], Table(rows)) for table in tables if (rows := without_empty_columns(table["rows"]))]
    waiting = list(grids)
    for line in lines:
        grid = next((grid for grid in grids if encloses(grid[0], line["box"])), None)
        if grid is None:
            reading.append(Line(line["text"], *line["box"]))
        elif grid in waiting:
            waiting.remove(grid)
            reading.append(grid[1])
    return reading + [table for _, table in waiting]


def without_empty_columns(rows: list[list[str]]) -> tuple[tuple[str, ...], ...]:
    return tuple(zip(*(column for column in zip(*rows) if any(column))))


def encloses(outer: list[float], inner: list[float]) -> bool:
    left, bottom, width, height = outer
    x = inner[0] + inner[2] / 2
    y = inner[1] + inner[3] / 2
    return left <= x <= left + width and bottom <= y <= bottom + height


def read_with_tesseract(paths: list[Path], languages: str) -> dict[Path, Reading]:
    installed = subprocess.run(
        ["tesseract", "--list-langs"], capture_output=True, text=True
    ).stdout.split()
    usable = "+".join(code for code in languages.split("+") if code in installed) or "eng"
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        readings = zip(paths, pool.map(lambda path: tesseract(path, usable), paths))
        return {path: reading for path, reading in readings if reading is not None}


def tesseract(path: Path, languages: str) -> Reading | None:
    try:
        process = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", languages, "tsv"],
            input=enlarged_png(path), capture_output=True, timeout=TESSERACT_TIMEOUT,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"}, check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        logger.warning(f"Tesseract could not read {path.name}: {error}")
        return None
    return parse_tsv(process.stdout.decode("utf-8", "replace"))


def enlarged_png(path: Path) -> bytes:
    with Image.open(path) as opened:
        image = opened.convert("RGB")
    needed = -(-TESSERACT_MIN_SHORT_SIDE // min(image.size))
    factor = min(TESSERACT_MAX_UPSCALE, needed)
    if factor > 1:
        image = image.resize((image.width * factor, image.height * factor), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", compress_level=1)
    return buffer.getvalue()


def parse_tsv(tsv: str) -> Reading:
    rows = [row.split("\t") for row in tsv.splitlines()[1:]]
    page = next((row for row in rows if row[0] == "1"), None)
    if page is None:
        return []
    page_width, page_height = int(page[8]), int(page[9])
    words = [row for row in rows if row[0] == "5" and row[11].strip()]

    reading: Reading = []
    for _, group in groupby(words, key=lambda row: row[1:5]):
        line = list(group)
        left = min(int(row[6]) for row in line)
        top = min(int(row[7]) for row in line)
        right = max(int(row[6]) + int(row[8]) for row in line)
        bottom = max(int(row[7]) + int(row[9]) for row in line)
        reading.append(Line(
            text=" ".join(row[11].strip() for row in line),
            left=left / page_width,
            bottom=1 - bottom / page_height,
            width=(right - left) / page_width,
            height=(bottom - top) / page_height,
        ))
    return reading
