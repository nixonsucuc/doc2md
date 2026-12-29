import argparse
import json
import logging
import sys
from dataclasses import replace
from pathlib import Path

from .model import counted
from .pipeline import ConversionError, Result, convert
from .settings import Settings


def main(arguments: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(message)s", stream=sys.stderr)
    settings = Settings.load()
    parser = build_parser(settings)
    options = parser.parse_args(arguments)
    if options.verbose:
        logging.getLogger("doc2md").setLevel(logging.INFO)
    if len(options.files) > 1 and options.output and options.output.suffix.lower() == ".md":
        parser.error("--output must be a folder when converting several files")

    settings = replace(
        settings,
        vision_model=options.model,
        vision_hard_cap=min(options.max_vision, settings.vision_hard_cap),
    )
    output = options.output
    if output and len(options.files) > 1:
        settings, output = replace(settings, output_dir=str(output)), None

    failures = 0
    for file in options.files:
        try:
            result = convert(
                file,
                settings,
                output=output,
                use_vision=not options.no_vision,
                approve_vision=options.vision_ok,
                keep_scans=options.keep_page_scans,
            )
        except ConversionError as error:
            failures += 1
            if options.json:
                print(json.dumps({"source": str(file), "error": str(error)}, ensure_ascii=False), flush=True)
            else:
                print(f"{file.name}: {error}", file=sys.stderr)
            continue
        if options.json:
            print(result.to_json(), flush=True)
        else:
            print(summary(result), file=sys.stderr)
            print(result.markdown, flush=True)
    return 1 if failures else 0


def count(text: str) -> int:
    number = int(text)
    if number < 0:
        raise ValueError
    return number


def build_parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doc2md",
        description="Convert documents to Markdown for language models. Prints the path of each Markdown file.",
    )
    parser.add_argument("files", nargs="+", type=Path, metavar="FILE")
    parser.add_argument("-o", "--output", type=Path, metavar="PATH",
                        help=f"a folder, or an .md file (default: {settings.output_dir}/<name>/)")
    parser.add_argument("--no-vision", action="store_true", help="never send a diagram to Gemini")
    parser.add_argument("--vision-ok", action="store_true",
                        help=f"approve describing more than {settings.vision_warn_threshold} diagrams")
    parser.add_argument("--max-vision", type=count, default=settings.vision_hard_cap, metavar="N",
                        help=f"describe at most N diagrams (never above {settings.vision_hard_cap})")
    parser.add_argument("-m", "--model", default=settings.vision_model, help="vision model (default: %(default)s)")
    parser.add_argument("--keep-page-scans", action="store_true", help="keep and link the image of each scanned page")
    parser.add_argument("--json", action="store_true", help="print one JSON result per file")
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress")
    return parser


def summary(result: Result) -> str:
    facts = [counted(result.pages, 'page')]
    if result.pages_read_by_ocr:
        facts.append(f"{result.pages_read_by_ocr} read by OCR")
    if result.diagrams_described:
        facts.append(f"{counted(result.diagrams_described, 'diagram')} described for {result.tokens:,} tokens")
    if result.diagrams_reused:
        facts.append(f"{counted(result.diagrams_reused, 'description')} reused")
    lines = [f"{Path(result.source).name}: {', '.join(facts)} in {result.seconds}s"]
    return "\n".join([*lines, *(f"  ! {warning}" for warning in result.warnings)])
