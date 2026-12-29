import re
import unicodedata
from pathlib import Path

import pypdfium2 as pdfium

from .regions import Region, Role

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
MARKUP = re.compile(r"</?\w+>|\]\([^)]*\)")


class SecondReader:
    def __init__(self, path: Path) -> None:
        try:
            self.pdf = pdfium.PdfDocument(path)
        except pdfium.PdfiumError:
            self.pdf = None

    def __enter__(self) -> "SecondReader":
        return self

    def __exit__(self, *_: object) -> None:
        if self.pdf:
            self.pdf.close()

    def disputed(self, index: int, layout: list[Region], elsewhere: str) -> set[str] | None:
        try:
            typed = set(numbers(self.pdf[index].get_textpage().get_text_bounded()))
        except (pdfium.PdfiumError, TypeError, IndexError):
            return None
        written = set(numbers("\n".join(region.text for region in layout if region.role is not Role.PICTURE)))
        drawn = [numbers(region.text) for region in layout if region.role is Role.PICTURE]
        known = set(numbers(elsewhere))
        lost = {number for number in typed - written - known if not any(is_run_of(number, labels) for labels in drawn)}
        return lost | (written - typed - known)


def numbers(text: str) -> list[str]:
    return NUMBER.findall(unicodedata.normalize("NFKC", MARKUP.sub("", text)))


def is_run_of(number: str, labels: list[str]) -> bool:
    for start in range(len(labels)):
        joined = ""
        for label in labels[start:]:
            joined += label
            if joined == number:
                return True
            if not number.startswith(joined):
                break
    return False
