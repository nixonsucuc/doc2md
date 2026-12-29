import re
from unittest import mock

import pymupdf

from doc2md import regions
from doc2md.furniture import strip_furniture
from tests import fixtures
from tests.support import LABELS, Isolated, column
from tests.test_furniture import typed

SENTENCES = [f"Sentence {number} stays in full." for number in range(12)]
NAVY = (0, 0, 0.4)
WHITE = (1, 1, 1)


class Drawn(Isolated):
    def page(self, draw, pages=1, finish=lambda page: None):
        pdf = pymupdf.open()
        for number in range(pages):
            sheet = pdf.new_page()
            draw(sheet)
            finish(sheet)
        pdf.save(self.tmp / "drawn.pdf")
        return self.tmp / "drawn.pdf"

    def prose(self, sheet):
        for row, sentence in enumerate(SENTENCES):
            sheet.insert_text((100, 120 + row * 20), sentence, fontsize=12)


class Upright(Drawn):
    def test_cropped_pages_keep_their_text_at_every_angle(self):
        for angle in (0, 90, 180, 270):
            def crop(sheet):
                sheet.set_cropbox(pymupdf.Rect(60, 60, 540, 700))
                sheet.set_rotation(angle)
            _, markdown = self.convert(self.page(self.prose, finish=crop))
            self.assertEqual([markdown.count(sentence) for sentence in SENTENCES], [1] * len(SENTENCES), angle)

    def test_a_page_set_sideways_is_turned(self):
        def sideways(sheet):
            for row, sentence in enumerate(SENTENCES):
                sheet.insert_text((100 + row * 20, 700), sentence, fontsize=12, rotate=90)
        pdf = pymupdf.open(self.page(sideways))
        regions.set_upright(pdf[0])
        self.assertEqual({span["dir"] for span in pdf[0].get_texttrace()}, {(1.0, 0.0)})


class Unseen(Drawn):
    def test_white_text_on_a_dark_band_stays_on_turned_pages(self):
        def band(sheet):
            self.prose(sheet)
            sheet.draw_rect(pymupdf.Rect(100, 500, 400, 540), fill=NAVY)
            sheet.insert_text((110, 525), "Balance due", fontsize=14, color=WHITE)
        _, markdown = self.convert(self.page(band, finish=lambda sheet: sheet.set_rotation(90)))
        self.assertIn("Balance due", markdown)

    def test_erasing_a_hidden_line_leaves_its_neighbours(self):
        def hidden(sheet):
            self.prose(sheet)
            sheet.insert_text((100, 500), "print shop note 936", fontsize=10, color=WHITE)
            sheet.insert_text((100, 511), "AMOUNT DUE FORTY", fontsize=10)
        _, markdown = self.convert(self.page(hidden))
        self.assertIn("AMOUNT DUE FORTY", markdown)
        self.assertNotIn("print shop", markdown)


class Furniture(Isolated):
    def test_footnotes_that_count_up_with_the_pages_stay(self):
        notes = ["1 Includes leases.", "2 Excludes the Madrid office.", "3 Restated.", "4 See the annex."]
        pages = [typed("Body", footer=[note]) for note in notes]
        strip_furniture(pages)
        self.assertEqual([page.footer for page in pages], [[note] for note in notes])


class Pictures(Drawn):
    def test_every_picture_in_a_table_is_kept(self):
        self.ocr_returns([])
        colours = [(200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40)]

        def catalogue(sheet):
            self.prose(sheet)
            for row, colour in enumerate(colours):
                top = 400 + row * 80
                photo = fixtures.gradient_photo((300, 200 + row))
                sheet.insert_image(pymupdf.Rect(100, top, 190, top + 60), stream=fixtures.png(photo))
                sheet.insert_text((220, top + 30), f"Item {row}", fontsize=12)
                sheet.insert_text((400, top + 30), f"{row}5.00", fontsize=12)
        result, _ = self.convert(self.page(catalogue), use_vision=False)
        self.assertEqual(result.images, len(colours))

    def test_a_photo_under_text_is_kept_without_the_text_and_never_leaves(self):
        self.ocr_returns(column("One", "Two", "Three", "Four", "Five", "Six"))

        def cover(sheet):
            sheet.insert_image(pymupdf.Rect(60, 100, 540, 460), stream=fixtures.png(fixtures.gradient_photo()))
            self.prose(sheet)
        result, markdown = self.convert(self.page(cover))
        self.assertEqual(result.images, 1)
        self.assertNotIn("> One", markdown)
        self.service.assert_not_called()

    def test_a_pasted_diagram_stays_unless_allowed(self):
        self.ocr_returns(LABELS)

        def paste(sheet):
            self.prose(sheet)
            sheet.insert_image(pymupdf.Rect(100, 420, 400, 620), stream=fixtures.png(fixtures.text_image("box")))
        source = self.page(paste)
        result, _ = self.convert(source)
        self.service.assert_not_called()
        self.assertIn("1 pasted picture not described", " ".join(result.warnings))
        self.configure(send_pasted_pictures=True)
        self.assertEqual(self.convert(source)[0].diagrams_described, 1)

    def test_a_stored_picture_that_cannot_be_opened_is_drawn_instead(self):
        def paste(sheet):
            self.prose(sheet)
            sheet.insert_image(pymupdf.Rect(100, 420, 400, 620), stream=fixtures.png(fixtures.gradient_photo()))
        self.enter(mock.patch("doc2md.pdf.original", return_value=b"not a picture"))
        self.assertEqual(self.convert(self.page(paste), use_vision=False)[0].images, 1)

    def test_a_receipt_alone_on_a_page_is_a_scan_and_never_leaves(self):
        self.ocr_returns(column("Total", "12.50", "Cash", "Change", "Thanks"))
        receipt = fixtures.png(fixtures.text_image("Total 12.50", "Cash", size=(400, 700)))
        result, _ = self.convert(self.page(lambda sheet: sheet.insert_image(pymupdf.Rect(200, 200, 340, 440), stream=receipt)))
        self.assertEqual(result.pages_read_by_ocr, 1)
        self.service.assert_not_called()

    def test_a_background_behind_text_is_reported(self):
        def poster(sheet):
            sheet.insert_image(sheet.rect, stream=fixtures.png(fixtures.gradient_photo()), keep_proportion=False)
            self.prose(sheet)
        result, _ = self.convert(self.page(poster), use_vision=False)
        self.assertIn("Left out the picture behind the text on page 1", result.warnings)


class SecondReader(Isolated):
    def test_a_failing_second_reader_is_reported_and_costs_nothing(self):
        import pypdfium2
        self.enter(mock.patch("doc2md.second_reading.pdfium.PdfDocument", side_effect=pypdfium2.PdfiumError("broken")))
        result, markdown = self.convert(fixtures.report_pdf(self.tmp / "report.pdf", pages=2))
        self.assertIn("Section B", markdown)
        self.assertTrue(re.match("Figures on pages 1–2 were read only once", result.warnings[0]))
