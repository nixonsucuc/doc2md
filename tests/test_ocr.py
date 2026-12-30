import json
import os
import shutil
import time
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
            return ocr.read_images([Path("a.png")], engine, languages, self.tmp).get(Path("a.png"))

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
            self.assertEqual(ocr.read_images([Path("a.png")], "vision", "eng", self.tmp), {})
        self.assertIn("no such image", logs.output[0])

    def announcements(self, script, pages=1):
        binary = self.tmp / "helper"
        binary.write_text(f"#!/bin/sh\n{script}\n")
        binary.chmod(0o755)
        paths, heard = [Path(f"{number}.png") for number in range(pages)], []
        with mock.patch.multiple(ocr, APPLE_VISION=binary, APPLE_VISION_USUAL_WAIT=1, APPLE_VISION_TIMEOUT=1.5):
            return heard, ocr.read_images(paths, "vision", "eng", self.tmp, heard.append)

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

    def reader_that_never_starts(self, engine, pages=1, second_wait=1.2):
        binary = self.tmp / "helper"
        binary.write_text(f"#!/bin/sh\n[ -e '{self.tmp}/starts' ] && wait={second_wait} || wait=1.2\necho started >> '{self.tmp}/starts'\nsleep $wait\necho 'no reader' >&2\n")
        binary.chmod(0o755)
        os.utime(binary, (0, 0))
        self.enter(mock.patch.multiple(ocr, APPLE_VISION=binary, APPLE_VISION_USUAL_WAIT=1))
        self.enter(mock.patch.object(ocr, "read_with_tesseract", lambda paths, _: {path: [Line("kept", 0, 0, 1, 1)] for path in paths}))
        self.enter(mock.patch.object(ocr, "has_tesseract", lambda engine: engine != "vision"))
        paths, heard = [Path(f"{number}.png") for number in range(pages)], []

        def read():
            with self.assertLogs("doc2md", "WARNING"):
                ocr.logger.warning("")
                return ocr.read_images(paths, engine, "eng", self.tmp, heard.append)

        return read, heard

    def starts(self):
        return len((self.tmp / "starts").read_text().splitlines())

    def test_a_reader_that_never_starts_gives_way_to_tesseract_after_one_wait(self):
        read, heard = self.reader_that_never_starts("auto", pages=ocr.APPLE_VISION_BATCH + 1)
        self.assertEqual(len(read()), ocr.APPLE_VISION_BATCH + 1)
        self.assertEqual((self.starts(), heard), (1, [True, False]))

    def test_without_tesseract_it_gets_a_second_chance_and_both_waits_are_announced(self):
        read, heard = self.reader_that_never_starts("vision")
        self.assertEqual(read(), {})
        self.assertEqual((self.starts(), heard), (2, [True, False] * 2))
        self.assertTrue(ocr.is_resting(self.tmp))

    def test_a_second_start_that_fails_at_once_also_counts(self):
        read, _ = self.reader_that_never_starts("vision", second_wait=0)
        self.assertEqual(read(), {})
        self.assertTrue(ocr.is_resting(self.tmp))

    def test_a_slow_refusal_keeps_the_pages_already_read(self):
        page = json.dumps(self.page(("kept", [0, 0, 1, 1])))
        script = f"case \"$*\" in *' 0.png'*) echo '{page}' ;; *) sleep 1.3 ;; esac; echo '1.png: refused' >&2"
        with self.assertLogs("doc2md", "WARNING"):
            _, readings = self.announcements(script, pages=2)
        self.assertEqual([path.name for path in readings], ["0.png"])
        self.assertFalse(ocr.failure_mark(self.tmp).exists())

    def test_the_next_documents_do_not_wait_until_the_rest_is_over_or_the_helper_is_rebuilt(self):
        read, _ = self.reader_that_never_starts("auto")
        read()
        read()
        self.assertEqual(self.starts(), 1)
        failed_at = time.time() - ocr.APPLE_VISION_REST - 1
        os.utime(ocr.failure_mark(self.tmp), (failed_at, failed_at))
        read()
        self.assertEqual(self.starts(), 2)
        os.utime(ocr.APPLE_VISION)
        os.utime(ocr.failure_mark(self.tmp), (time.time() - 5,) * 2)
        read()
        self.assertEqual(self.starts(), 3)

    def test_the_report_says_that_the_reader_is_not_starting_and_what_was_used(self):
        self.reader_that_never_starts("auto")
        scan = self.save("scan.png", fixtures.text_image("INVOICE 4250"))
        for engine, expected in (("auto", "It used Tesseract"), ("auto", "It used Tesseract"), ("vision", "set it to auto")):
            self.configure(ocr_engine=engine)
            result, markdown = self.convert(scan)
            self.assertIn(expected, next(warning for warning in result.warnings if "not starting" in warning))
            self.assertIn("not starting", markdown)
            self.assertEqual("kept" in markdown, engine == "auto")

    def test_the_report_says_so_even_when_the_failure_cannot_be_remembered(self):
        self.reader_that_never_starts("auto")
        self.settings.state.write_text("not a folder")
        result, _ = self.convert(self.save("scan.png", fixtures.text_image("INVOICE 4250")))
        self.assertTrue(any("not starting" in warning for warning in result.warnings))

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
        return reflow(ocr.read_images([path], "tesseract", "eng+spa", self.tmp)[path])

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
        reading = ocr.read_images([self.tmp / "table.png"], "vision", "eng+spa", self.tmp)[self.tmp / "table.png"]
        self.assertEqual(reading, [Table((("Region", "Units", "Growth"), ("North", "1200", "12%"), ("South", "980", "8%")))])
