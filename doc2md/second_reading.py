import re
import unicodedata
from pathlib import Path

import pypdfium2 as pdfium

from .regions import Region, Role

DIGITS = re.compile(r"\d+")
MARKUP = re.compile(r"</?\w+>|\]\([^)]*\)|\\\\")


class SecondReader:
    def __init__(self, path: Path) -> None:
        self.pdf = pdfium.PdfDocument(path)

    def __enter__(self) -> "SecondReader":
        return self

    def __exit__(self, *_: object) -> None:
        self.pdf.close()

    def disputed(self, index: int, layout: list[Region], unseen: str) -> set[str]:
        typed = numbers(self.pdf[index].get_textpage().get_text_bounded())
        written = set(numbers("\n".join(region.text for region in layout if region.role is not Role.PICTURE)))
        drawn = numbers("\n".join(region.text for region in layout if region.role is Role.PICTURE))
        lost = set(typed) - written - set(numbers(unseen))
        return {number for number in lost if number not in "".join(drawn)} | written - set(typed)


def numbers(text: str) -> list[str]:
    return DIGITS.findall(unicodedata.normalize("NFKC", MARKUP.sub("", text)))
