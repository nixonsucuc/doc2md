import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from doc2md import Settings, convert
from doc2md.model import Line, Table
from doc2md.services import Answer


def line(text, left=0.10, bottom=0.50, width=0.40, height=0.013):
    return Line(text, left, bottom, width, height)


def column(*texts, top=0.90, pitch=0.02, **geometry):
    return [line(text, bottom=top - index * pitch, **geometry) for index, text in enumerate(texts)]


def report_page(title="Results by region", header="ANNUAL REVIEW 2025", number="41"):
    return [
        line(header, left=0.083, bottom=0.940, width=0.179, height=0.0189),
        line(title, left=0.084, bottom=0.856, width=0.251, height=0.0305),
        line("Revenue rose in every region where stores had been open for more than a", left=0.085, bottom=0.812, width=0.624, height=0.0220),
        line("year, and managers credited longer opening hours for most of it.", left=0.083, bottom=0.789, width=0.551, height=0.0251),
        line(number, left=0.494, bottom=0.039, width=0.021, height=0.0116),
    ]


LABELS = column("Start", "Middle", "End", "Step", pitch=0.2)
PROSE = column(*["the quick brown fox jumps over the lazy dog again"] * 6)
SCHEDULE = [Table((("Day", "Class"), ("Mon", "Ballet")))]


class Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="doc2md-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        environment = {"DOC2MD_HOME": str(self.tmp / "state"), "GEMINI_API_KEY": "test-key", "OPENROUTER_API_KEY": "", "DOC2MD_API_KEY": ""}
        self.enter(mock.patch.dict(os.environ, environment))
        self.service = self.enter(mock.patch("doc2md.vision.ask", return_value=Answer("## Flow", 2000, "model-test")))
        self.settings = Settings(output_dir=str(self.tmp / "out"), state=self.tmp / "state")

    def enter(self, patcher):
        started = patcher.start()
        self.addCleanup(patcher.stop)
        return started

    def ocr_returns(self, reading):
        self.enter(mock.patch("doc2md.ocr.available", return_value=True))
        self.enter(mock.patch("doc2md.ocr.read_images", lambda paths, *_: {path: list(reading) for path in paths}))

    def configure(self, **changes):
        self.settings = replace(self.settings, **changes)

    def convert(self, source, **options):
        result = convert(source, self.settings, **options)
        return result, Path(result.markdown).read_text("utf-8")

    def save(self, name, image):
        path = self.tmp / name
        image.save(path)
        return path
