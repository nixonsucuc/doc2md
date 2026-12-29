import argparse
import json
import logging
import sys
from dataclasses import replace
from functools import partial
from pathlib import Path

from .model import counted
from .pipeline import ConversionError, Result, convert
from .settings import DEFAULTS, Settings

PREPARING = "macOS is preparing its text reader. This can take a few minutes the first time."
ERASE_LINE = "\r\033[K"


def main(arguments: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(message)s", stream=sys.stderr)
    settings = Settings.load()
    parser = build_parser(settings)
    options = parser.parse_args(arguments)
    if options.verbose:
        logging.getLogger("doc2md").setLevel(logging.INFO)
    if len(options.files) > 1 and options.output and options.output.suffix.lower() == ".md":
        parser.error("--output must be a folder when converting more than one file; remove the .md extension or pass one file at a time.")

    service = options.service or settings.vision_service
    settings = replace(
        settings,
        vision_service=service,
        vision_model=options.model or (settings.vision_model if service == settings.vision_service else ""),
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
                as_scan=options.as_scan,
                on_preparing=partial(report_preparing, file) if options.progress else show_preparing,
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


def report_preparing(file: Path, preparing: bool) -> None:
    print(json.dumps({"source": str(file), "preparing": preparing}, ensure_ascii=False), flush=True)


def show_preparing(preparing: bool) -> None:
    if sys.stderr.isatty():
        print(PREPARING if preparing else ERASE_LINE, end="", file=sys.stderr, flush=True)
    elif preparing:
        print(PREPARING, file=sys.stderr, flush=True)


def count(text: str) -> int:
    number = int(text)
    if number < 0:
        raise ValueError
    return number


def build_parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doc2md",
        description="Convert documents into Markdown files for language models, then print each Markdown file path.",
    )
    parser.add_argument("files", nargs="+", type=Path, metavar="FILE")
    parser.add_argument("-o", "--output", type=Path, metavar="PATH",
                        help=f"folder or .md file path to save to (default: {settings.output_dir}/<name>/)")
    parser.add_argument("--no-vision", action="store_true", help="skip diagram descriptions so nothing leaves this machine")
    parser.add_argument("--vision-ok", action="store_true",
                        help=f"allow describing more than {settings.vision_warn_threshold} diagrams without pausing")
    parser.add_argument("--max-vision", type=count, default=settings.vision_hard_cap, metavar="N",
                        help=f"describe at most N diagrams in this document (document limit: {settings.vision_hard_cap})")
    parser.add_argument("--service", metavar="NAME",
                        help=f"who describes diagrams: {', '.join(DEFAULTS['services'])}, or the address of any service that accepts "
                             f"OpenAI-style requests, such as http://localhost:11434/v1 (default: {settings.vision_service})")
    parser.add_argument("-m", "--model", help="model for diagram descriptions (default: the one recommended for the service)")
    parser.add_argument("--as-scan", action="store_true", help="read every PDF page as an image, for files whose text comes out scrambled")
    parser.add_argument("--keep-page-scans", action="store_true", help="save and link the image of each scanned page")
    parser.add_argument("--json", action="store_true", help="print one JSON summary per file for scripts")
    parser.add_argument("--progress", action="store_true",
                        help="also print a JSON line when macOS starts and stops preparing its text reader, for scripts")
    parser.add_argument("-v", "--verbose", action="store_true", help="show conversion progress")
    return parser


def round_off(number: int) -> int:
    return round(number, 2 - len(str(number)))


def summary(result: Result) -> str:
    facts = [counted(result.pages, 'page'), f"about {counted(round_off(result.length_in_tokens), 'token')}"]
    if result.pages_read_by_ocr:
        facts.append(f"{result.pages_read_by_ocr} scanned")
    if result.diagrams_described:
        facts.append(f"{counted(result.diagrams_described, 'diagram')} described ({result.tokens:,} tokens used)")
    if result.diagrams_reused:
        facts.append(f"{counted(result.diagrams_reused, 'description')} reused")
    lines = [f"{Path(result.source).name}: {', '.join(facts)} in {result.seconds}s"]
    return "\n".join([*lines, *(f"  ! {warning}" for warning in result.warnings)])
