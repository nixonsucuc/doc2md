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
