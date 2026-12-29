import re
import unittest
from pathlib import Path

from doc2md import classify, furniture, layout, ocr, pdf, pipeline, regions, sources, tables, words

DOCUMENT = Path(__file__).parent.parent / "docs" / "calibration.md"
ROW = re.compile(r"^\| `(\w+)` \| ([\d.]+) \|", re.MULTILINE)
UNCALIBRATED = {"APPLE_VISION_TIMEOUT", "APPLE_VISION_PREPARATION_TIMEOUT", "APPLE_VISION_BATCH", "TESSERACT_TIMEOUT", "TEXT_FLAGS", "PAINTED", "STYLES", "INVISIBLE", "CLIPPED", "BEFORE_ANY_BOX"}


class Calibration(unittest.TestCase):
    def test_the_document_and_the_code_agree(self):
        in_code = {
            name: value
            for module in (classify, furniture, layout, ocr, pdf, pipeline, regions, sources, tables, words)
            for name, value in vars(module).items()
            if name.isupper() and isinstance(value, (int, float)) and name not in UNCALIBRATED
        }
        in_document = {name: float(value) for name, value in ROW.findall(DOCUMENT.read_text("utf-8"))}
        self.assertEqual(in_document, in_code)
