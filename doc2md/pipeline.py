import json
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import classify, ocr, vision
from .assemble import assemble
from .furniture import strip_furniture
from .images import ImageFolder
from .model import Document, Figure, Kind, counted
from .settings import Settings
from .sources import SUPPORTED, read_document


CHARACTERS_PER_TOKEN = 3.6


class ConversionError(Exception):
    pass


@dataclass(frozen=True)
class Destination:
    markdown: Path
    images: Path
    report: Path

    @classmethod
    def inside(cls, folder: Path, source: Path) -> "Destination":
        return cls(folder / f"{source.stem}.md", folder / "images", folder / "report.json")

    @classmethod
    def beside(cls, markdown: Path) -> "Destination":
        siblings = markdown.with_suffix("")
        return cls(
            markdown,
            siblings.with_name(f"{siblings.name}_images"),
            siblings.with_name(f"{siblings.name}_report.json"),
        )


@dataclass
class Result:
    source: str
    markdown: str
    pages: int
    length_in_tokens: int
    pages_read_by_ocr: int
    images: int
    diagrams_described: int
    diagrams_reused: int
    diagrams_undescribed: int
    undescribed_reason: str | None
    undescribed_tokens: int
    tokens: int
    daily_budget: int
    seconds: float
    warnings: list[str] = field(default_factory=list)

    def to_json(self, **options) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, **options)


def destination_for(source: Path, output: Path | None, settings: Settings) -> Destination:
    if output is None:
        return Destination.inside(claim_folder(settings.output_root, source), source)
    if output.suffix.lower() == ".md":
        return Destination.beside(output)
    return Destination.inside(output, source)


def claim_folder(root: Path, source: Path) -> Path:
    name = f"{source.stem}-{source.suffix.lstrip('.').lower()}"
    attempt = 1
    folder = root / source.stem
    while owner(folder) not in (None, str(source)):
        folder = root / (name if attempt == 1 else f"{name}-{attempt}")
        attempt += 1
    return folder


def owner(folder: Path) -> str | None:
    try:
        return json.loads((folder / "report.json").read_text("utf-8"))["source"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def convert(
    source: Path,
    settings: Settings | None = None,
    *,
    output: Path | None = None,
    use_vision: bool = True,
    approve_vision: bool = False,
    keep_scans: bool = False,
    as_scan: bool = False,
    on_preparing: ocr.OnPreparing = ocr.ignore,
) -> Result:
    started = time.monotonic()
    settings = settings or Settings.load()
    source = source.resolve()
    if not source.exists():
        raise ConversionError(f"Nothing at {source}. Check the path and try again.")
    if source.is_file() and source.suffix.lower() not in SUPPORTED:
        raise ConversionError(
            f"Cannot convert {source.suffix or 'files without an extension'}. Export it as PDF or another supported format."
        )

    destination = destination_for(source, output and output.resolve(), settings)
    if destination.markdown == source:
        raise ConversionError("Output path matches the source file. Choose a different location with --output.")
    images = ImageFolder(destination.images)

    with tempfile.TemporaryDirectory(prefix="doc2md-") as scratch:
        scans = images if keep_scans else ImageFolder(Path(scratch), linked=False)
        try:
            document = read_document(source, images, scans, as_scan)
        except Exception as error:
            raise ConversionError(f"Could not read {source.name}: {error}") from error
        classify_figures(document)
        read_figures(document, settings, on_preparing)
        discard_decoration(document, images)
        diagrams = find_diagrams(document)
        if not settings.send_pasted_pictures:
            kept = [figure for figure in diagrams if figure.is_pasted]
            diagrams = [figure for figure in diagrams if not figure.is_pasted]
            if kept:
                document.warnings.append(
                    f"{counted(len(kept), 'pasted picture')} not described: pictures pasted into a PDF "
                    "stay on this computer; allow them in Settings or with send_pasted_pictures"
                )
        outcome = vision.describe(diagrams, settings, enabled=use_vision and settings.vision_enabled, approved=approve_vision)
        for _, pages in document.files:
            strip_furniture(pages)
        if images.unread:
            names = ", ".join(dict.fromkeys(name or "unnamed" for name in images.unread))
            document.warnings.append(f"Could not open {counted(len(images.unread), 'image')}: {names}")
        if outcome.undescribed:
            document.warnings.append(
                f"{counted(outcome.undescribed, 'diagram')} not described: {outcome.explanation}"
            )
        markdown = assemble(document)

    result = Result(
        source=str(source),
        markdown=str(destination.markdown),
        pages=len(document.pages),
        length_in_tokens=round(len(markdown) / CHARACTERS_PER_TOKEN),
        pages_read_by_ocr=sum(figure.kind is Kind.SCAN for figure in document.figures),
        images=sum(figure.kind not in (Kind.SCAN, Kind.DECORATION) for figure in document.figures),
        diagrams_described=outcome.described,
        diagrams_reused=outcome.reused,
        diagrams_undescribed=outcome.undescribed,
        undescribed_reason=outcome.reason.value if outcome.reason else None,
        undescribed_tokens=outcome.undescribed_tokens,
        tokens=outcome.tokens,
        daily_budget=settings.vision_daily_budget,
        seconds=round(time.monotonic() - started, 1),
        warnings=document.warnings,
    )
    destination.markdown.parent.mkdir(parents=True, exist_ok=True)
    destination.markdown.write_text(markdown, "utf-8")
    destination.report.write_text(result.to_json(indent=2) + "\n", "utf-8")
    return result


def classify_figures(document: Document) -> None:
    for page in document.pages:
        for figure in page.all_figures:
            if figure.kind is not None:
                continue
            pixels = classify.measure(figure.path)
            figure.edge_density = pixels.edges
            figure.kind = classify.classify(pixels)
            if figure.is_read and figure.kind is Kind.DECORATION:
                figure.kind = Kind.TEXT
            if figure is page.facsimile and figure.kind is not Kind.PHOTO:
                figure.kind = Kind.TEXT


def read_figures(document: Document, settings: Settings, on_preparing: ocr.OnPreparing) -> None:
    readable = [
        figure for page in document.pages for figure in page.all_figures
        if not figure.is_read and (
            figure.kind in (Kind.SCAN, Kind.TEXT, Kind.FLAT_ART)
            or (figure is page.facsimile and figure.kind is Kind.PHOTO)
        )
    ]
    if not readable:
        return
    if not ocr.available(settings.ocr_engine):
        document.warnings.append(
            f"Could not read text in {counted(len(readable), 'image')}: no OCR engine is installed. Run mac/build.sh on macOS or install Tesseract."
        )
        return

    def warn_not_starting() -> None:
        document.warnings.append(
            f"Apple's text reader is not starting, so doc2md did without it for {counted(len(readable), 'image')}. "
            f"{instead_of_apple_vision(settings.ocr_engine)}. "
            f"doc2md tries it again after {ocr.APPLE_VISION_REST // 60} minutes; restarting the Mac may help"
        )

    readings = ocr.read_images(
        [figure.path for figure in readable], settings.ocr_engine, settings.ocr_languages, settings.state,
        on_preparing, warn_not_starting,
    )
    failed = 0
    for figure in readable:
        was_read = figure.path in readings
        figure.reading = readings.get(figure.path) or figure.reading
        if figure.kind is Kind.FLAT_ART:
            figure.kind = Kind.DECORATION if was_read and not figure.reading else Kind.TEXT
        failed += not was_read and figure.kind is not Kind.SCAN
    if failed:
        document.warnings.append(f"Could not read text in {counted(failed, 'image')}")

    for name, pages in document.files:
        blank = [
            str(number) for number, page in enumerate(pages, 1)
            if page.facsimile and page.facsimile.kind is Kind.SCAN and not page.facsimile.reading
        ]
        if blank:
            place = f" of {name}" if name else ""
            document.warnings.append(f"No text found on scanned page {', '.join(blank)}{place}")


def instead_of_apple_vision(engine: str) -> str:
    if ocr.has_tesseract(engine):
        return "It used Tesseract, which loses tables"
    if engine == "vision":
        return "The ocr_engine setting allows no other reader; set it to auto to use Tesseract"
    return "Installing Tesseract adds a second reader"


def find_diagrams(document: Document) -> list[Figure]:
    for figure in document.figures:
        if classify.reads_as_diagram(figure):
            figure.kind = Kind.DIAGRAM
    return [figure for figure in document.figures if figure.kind is Kind.DIAGRAM]


def discard_decoration(document: Document, images: ImageFolder) -> None:
    kept = {figure.path for figure in document.figures if figure.kind is not Kind.DECORATION}
    for figure in document.figures:
        if figure.kind is Kind.DECORATION and figure.path not in kept:
            figure.path.unlink(missing_ok=True)
    if images.path.is_dir() and not any(images.path.iterdir()):
        images.path.rmdir()
