import json
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from doc2md import ocr
from doc2md.layout import reflow
from doc2md.model import Line, Table
from tests import fixtures
from tests.support import Isolated


def helper(path: Path, *pages) -> Path:
    output = "\n".join(json.dumps(page, ensure_ascii=False) for page in pages)
    path.write_text(f"#!/bin/sh\ncat <<'EOF'\n{output}\nEOF\n", "utf-8")
    path.chmod(0o755)
    return path


class AppleVisionHelper(Isolated):
    def read(self, *pages, languages="eng+spa", engine="vision"):
        binary = helper(self.tmp / "helper", *pages)
        with mock.patch.object(ocr, "APPLE_VISION", binary):
            return ocr.read_images([Path("a.png")], engine, languages).get(Path("a.png"))

    def page(self, *lines, tables=()):
        return {"index": 0, "lines": [{"text": text, "box": box} for text, box in lines], "tables": list(tables)}

    def test_a_table_takes_the_place_of_the_lines_inside_it(self):
        table = {"box": [0.1, 0.4, 0.8, 0.2], "rows": [["North", "12%"]]}
        reading = self.read(self.page(
            ("above", [0.1, 0.8, 0.3, 0.02]), ("North", [0.1, 0.5, 0.1, 0.02]), ("12%", [0.6, 0.5, 0.1, 0.02]),
            ("below", [0.1, 0.2, 0.3, 0.02]), tables=[table],
        ))
        self.assertEqual(reading, [
            Line("above", 0.1, 0.8, 0.3, 0.02), Table((("North", "12%"),)), Line("below", 0.1, 0.2, 0.3, 0.02),
        ])

    def test_a_table_is_never_lost_and_an_empty_one_hides_nothing(self):
        found = {"box": [0.1, 0.4, 0.8, 0.2], "rows": [["North", "12%"]]}
        empty = {"box": [0.1, 0.7, 0.8, 0.2], "rows": [["", ""]]}
        reading = self.read(self.page(("above", [0.1, 0.8, 0.3, 0.02]), tables=[empty, found]))
        self.assertEqual(reading, [Line("above", 0.1, 0.8, 0.3, 0.02), Table((("North", "12%"),))])

    def test_a_failing_helper_is_reported(self):
        binary = self.tmp / "helper"
        binary.write_text("#!/bin/sh\necho 'a.png: no such image' >&2\nexit 1\n")
        binary.chmod(0o755)
        with mock.patch.object(ocr, "APPLE_VISION", binary), self.assertLogs("doc2md", "WARNING") as logs:
            self.assertEqual(ocr.read_images([Path("a.png")], "vision", "eng"), {})
        self.assertIn("no such image", logs.output[0])

    def announcements(self, script, pages=1):
        binary = self.tmp / "helper"
        binary.write_text(f"#!/bin/sh\n{script}\n")
        binary.chmod(0o755)
        paths, heard = [Path(f"{number}.png") for number in range(pages)], []
        with mock.patch.multiple(ocr, APPLE_VISION=binary, APPLE_VISION_USUAL_WAIT=1, APPLE_VISION_TIMEOUT=1.5):
            return heard, ocr.read_images(paths, "vision", "eng", heard.append)

    def test_a_long_silence_before_the_first_page_is_announced_and_never_cut_off(self):
        heard, readings = self.announcements(f"sleep 2; echo '{json.dumps(self.page())}'")
        self.assertEqual((heard, readings), ([True, False], {Path("0.png"): []}))

    def test_a_quick_scan_announces_nothing(self):
        heard, readings = self.announcements(f"echo '{json.dumps(self.page())}'")
        self.assertEqual((heard, readings), ([], {Path("0.png"): []}))

    def test_a_slow_page_after_the_first_batch_announces_nothing(self):
        later = f'case "$*" in *" 0.png"*) ;; *) sleep 1.3 ;; esac; echo \'{json.dumps(self.page())}\''
        heard, readings = self.announcements(later, pages=ocr.APPLE_VISION_BATCH + 1)
        self.assertEqual(heard, [])
        self.assertIn(Path(f"{ocr.APPLE_VISION_BATCH}.png"), readings)

    def test_a_helper_stuck_after_its_first_page_is_stopped(self):
        with self.assertLogs("doc2md", "WARNING") as logs:
            heard, _ = self.announcements(f"echo '{json.dumps(self.page())}'; exec sleep 30")
        self.assertEqual(heard, [])
        self.assertIn("timed out", logs.output[0])

    def test_an_image_refused_once_is_tried_again(self):
        page = json.dumps(self.page(("kept", [0, 0, 1, 1])))
        script = f"case \"$*\" in *' 0.png'*) echo '{page}'; echo '1.png: busy' >&2 ;; *) echo '{page}' ;; esac"
        with self.assertLogs("doc2md", "WARNING"):
            _, readings = self.announcements(script, pages=2)
        self.assertEqual([reading[0].text for reading in readings.values()], ["kept", "kept"])

    def test_cyrillic_lookalikes_are_latin_unless_cyrillic_was_asked_for(self):
        page = self.page(("А6 НЗ", [0, 0, 1, 1]))
        self.assertEqual(self.read(page)[0].text, "A6 H3")
        self.assertEqual(self.read(page, languages="rus")[0].text, "А6 НЗ")

    def test_an_outdated_helper_is_reported(self):
        with self.assertLogs("doc2md", "WARNING"):
            self.assertIsNone(self.read("plain text"))


@unittest.skipUnless(shutil.which("tesseract"), "needs tesseract")
class Tesseract(Isolated):
    def read(self, image):
        path = self.save("image.png", image)
        return reflow(ocr.read_images([path], "tesseract", "eng+spa")[path])

    def test_lines_and_layout(self):
        text = self.read(fixtures.text_image("the invoice total for March", "was 4250 dollars"))
        self.assertEqual(text, "the invoice total for March was 4250 dollars")

    def test_small_images_are_enlarged_first(self):
        small = fixtures.text_image("INVOICE 4250").resize((250, 75))
        self.assertIn("4250", self.read(small))


@unittest.skipUnless(os.access(ocr.APPLE_VISION, os.X_OK), "needs mac/build.sh")
class AppleVision(Isolated):
    def test_a_scanned_table_survives(self):
        path = self.tmp / "table.pdf"
        import pymupdf

        with pymupdf.open() as pdf:
            page = pdf.new_page()
            for row, cells in enumerate((("Region", "Units", "Growth"), ("North", "1200", "12%"), ("South", "980", "8%"))):
                for column, cell in enumerate(cells):
                    box = pymupdf.Rect(72 + column * 140, 100 + row * 28, 212 + column * 140, 128 + row * 28)
                    page.draw_rect(box)
                    page.insert_text((box.x0 + 6, box.y0 + 19), cell, fontsize=12)
            page.get_pixmap(dpi=200).save(self.tmp / "table.png")
        reading = ocr.read_images([self.tmp / "table.png"], "vision", "eng+spa")[self.tmp / "table.png"]
        self.assertEqual(reading, [Table((("Region", "Units", "Growth"), ("North", "1200", "12%"), ("South", "980", "8%")))])
