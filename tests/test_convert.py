import json
import re
import shutil
import subprocess
import unittest
import zipfile
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from unittest import mock

import pymupdf
from PIL import Image

from doc2md import ConversionError
from doc2md.images import ImageFolder
from doc2md.pdf import read_pdf
from tests import fixtures
from tests.support import LABELS, Isolated, column, line


class Pdf(Isolated):
    def test_every_page_is_anchored_and_the_running_head_is_gone(self):
        result, markdown = self.convert(fixtures.report_pdf(self.tmp / "report.pdf"))
        self.assertEqual(result.pages, 4)
        for number, section in enumerate("ABCD", 1):
            self.assertIn(f"<!-- page {number} -->\n\n# Section {section}\n", markdown)
        self.assertNotIn("ANNUAL REVIEW", markdown)

    def test_a_declared_title_leads_unless_the_text_opens_with_a_heading(self):
        _, titled = self.convert(fixtures.report_pdf(self.tmp / "a.pdf", pages=1, title="Yearbook"))
        _, headed = self.convert(fixtures.linked_pdf(self.tmp / "b.pdf", title="Bookings"))
        _, filename = self.convert(fixtures.report_pdf(self.tmp / "c.pdf", pages=1, title="draft.docx"))
        self.assertTrue(titled.startswith("# Yearbook\n"))
        self.assertNotIn("Bookings", headed)
        self.assertNotIn("draft", filename)

    def test_images_follow_the_text_of_their_page(self):
        self.ocr_returns(column("INVOICE 4250"))
        result, markdown = self.convert(fixtures.illustrated_pdf(self.tmp / "report.pdf"))
        self.assertEqual(result.images, 2)
        first, second = markdown.split("<!-- page 2 -->")
        self.assertLess(first.index("Quarterly report"), first.index("](images/page1-"))
        self.assertIn("> INVOICE 4250", first)
        self.assertIn("](images/page2-", second)

    def test_scanned_pages_become_text_and_leave_no_image(self):
        self.ocr_returns([line("CONTENTS", bottom=0.9, width=0.1), *column("chapter one opens", "on a quiet street", top=0.8)])
        result, markdown = self.convert(fixtures.scanned_pdf(self.tmp / "book.pdf", fixtures.gradient_photo()))
        self.assertEqual(result.pages_read_by_ocr, 1)
        self.assertEqual(markdown, "## CONTENTS\n\nchapter one opens on a quiet street\n")
        self.assertFalse((Path(result.markdown).parent / "images").exists())

    def test_scans_can_be_kept(self):
        self.ocr_returns(column("words"))
        source = fixtures.scanned_pdf(self.tmp / "book.pdf", fixtures.gradient_photo())
        result, markdown = self.convert(source, keep_scans=True)
        self.assertRegex(markdown, r"^!\[page1\]\(images/page1-\w+\.jpeg\)\n\nwords\n$")
        self.assertEqual(len(list((Path(result.markdown).parent / "images").iterdir())), 1)

    def test_an_unreadable_scan_is_reported(self):
        self.ocr_returns([])
        result, _ = self.convert(fixtures.scanned_pdf(self.tmp / "book.pdf", fixtures.gradient_photo()))
        self.assertEqual(result.warnings, ["No text found on scanned page 1"])

    def test_words_split_across_scanned_lines_use_the_whole_document(self):
        readings = iter([column("attention-based models"), column("an attention-", "based famil-", "iarity")])
        self.enter(mock.patch("doc2md.ocr.available", return_value=True))
        self.enter(mock.patch("doc2md.ocr.read_images", lambda paths, *_: {path: next(readings) for path in paths}))
        source = fixtures.scanned_pdf(self.tmp / "book.pdf", fixtures.gradient_photo(), fixtures.gradient_photo((700, 500)))
        self.assertIn("an attention-based familiarity", self.convert(source)[1])

    def test_numbered_chapters_survive(self):
        _, markdown = self.convert(fixtures.chapters_pdf(self.tmp / "chapters.pdf"))
        for number in range(1, 5):
            self.assertIn(f"<!-- page {number} -->\n\n# Chapter {number}\n", markdown)

    def test_losing_the_structure_of_a_pdf_is_reported(self):
        self.enter(mock.patch("pdf_inspector.extract_pages_markdown", side_effect=RuntimeError("no parser")))
        result, markdown = self.convert(fixtures.report_pdf(self.tmp / "report.pdf"))
        self.assertIn("no parser", result.warnings[0])
        self.assertIn("Section D", markdown)
        self.assertNotIn("ANNUAL REVIEW", markdown)

    def test_a_link_that_begins_another_is_kept(self):
        source = fixtures.linked_words_pdf(
            self.tmp / "links.pdf", {"pricing": "https://example.com/pricing", "homepage": "https://example.com"}
        )
        _, markdown = self.convert(source)
        self.assertIn("(https://example.com/pricing)", markdown)
        self.assertIn("(https://example.com)", markdown)

    def test_running_heads_go_from_rotated_pages(self):
        for angle in (90, 270):
            _, markdown = self.convert(fixtures.rotated_pdf(self.tmp / f"turned{angle}.pdf", angle))
            self.assertNotIn("ANNUAL REVIEW", markdown)
            self.assertEqual(markdown.count("Opening line"), 3)

    def test_link_annotations_become_links(self):
        _, markdown = self.convert(fixtures.linked_pdf(self.tmp / "links.pdf"))
        self.assertIn("[Schedule a consultation today](https://example.com/book)", markdown)

    def test_the_readers_highlights_and_notes_are_kept(self):
        with pymupdf.open(fixtures.report_pdf(self.tmp / "plain.pdf")) as pdf:
            second_page, third_page = pdf[1], pdf[2]
            mark = second_page.add_highlight_annot(second_page.search_for("three new markets")[0])
            mark.set_info(content="Which ones?")
            mark.update()
            third_page.add_text_annot((72, 400), "Ask Ana")
            pdf.save(self.tmp / "marked.pdf")
        _, markdown = self.convert(self.tmp / "marked.pdf")
        second, third = markdown.split("<!-- page 2")[1].split("<!-- page 3")
        self.assertIn("**Reader's notes:**\n\n- Highlighted: “three new markets” Note: Which ones?", second)
        self.assertIn("- Note: Ask Ana", third.split("<!-- page 4")[0])

    def test_a_typed_pdf_can_be_read_as_a_scan(self):
        self.ocr_returns(column("What the page shows"))
        result, markdown = self.convert(fixtures.report_pdf(self.tmp / "report.pdf"), as_scan=True)
        self.assertEqual(result.pages_read_by_ocr, 4)
        self.assertIn("What the page shows", markdown)
        self.assertNotIn("three new markets", markdown)

    def test_a_locked_pdf_says_so(self):
        with self.assertRaisesRegex(ConversionError, "password-protected"):
            self.convert(fixtures.locked_pdf(self.tmp / "locked.pdf"))

    def test_rows_of_dots_do_not_hide_the_running_head(self):
        _, markdown = self.convert(fixtures.dotted_pdf(self.tmp / "dotted.pdf"))
        self.assertIn("Entry 312", markdown)
        self.assertNotIn("ANNUAL REVIEW", markdown)

    def test_what_was_typed_into_a_form_is_in_the_picture_of_the_page(self):
        folder = ImageFolder(self.tmp / "scans")
        page = read_pdf(fixtures.filled_form_pdf(self.tmp / "form.pdf"), folder, folder, as_scan=True).pages[0]
        with Image.open(page.facsimile.path) as picture:
            darkest, _ = picture.convert("L").getextrema()
        self.assertLess(darkest, 60)

    def test_a_broken_pdf_fails_plainly(self):
        source = self.tmp / "broken.pdf"
        source.write_bytes(b"not a pdf")
        with self.assertRaises(ConversionError):
            self.convert(source)
        self.assertFalse((self.tmp / "out").exists())


class DrawnDiagram(Isolated):
    def setUp(self):
        super().setUp()
        self.source = fixtures.drawn_diagram_pdf(self.tmp / "map.pdf")

    def test_the_description_replaces_the_scrambled_text_and_keeps_links(self):
        _, markdown = self.convert(self.source)
        self.assertIn("<!-- diagram described by model-test -->\n\n## Flow", markdown)
        self.assertIn("https://example.com/mission", markdown)
        self.assertNotIn("Theatre", markdown)

    def test_without_a_description_the_text_and_the_image_stay(self):
        result, markdown = self.convert(self.source, use_vision=False)
        self.assertIn("Theatre", markdown)
        self.assertIn("](images/page1-", markdown)
        self.assertEqual(result.diagrams_undescribed, 1)


class OtherFormats(Isolated):
    def test_a_docx_image_stays_between_its_paragraphs(self):
        self.ocr_returns(column("INVOICE 4250"))
        _, markdown = self.convert(fixtures.docx(self.tmp / "notes.docx", fixtures.text_image("INVOICE 4250")))
        positions = [markdown.index(part) for part in ("Before the picture", "](images/", "> INVOICE 4250", "After the picture")]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("data:image", markdown)

    def test_a_logo_leaves_no_trace(self):
        result, markdown = self.convert(fixtures.docx(self.tmp / "notes.docx", fixtures.small_logo()))
        self.assertNotIn("![", markdown)
        self.assertEqual(result.images, 0)
        self.assertFalse((Path(result.markdown).parent / "images").exists())

    def test_flat_art_stays_only_if_it_says_something(self):
        source = fixtures.docx(self.tmp / "notes.docx", fixtures.text_image("box"))
        self.ocr_returns(column("box"))
        self.assertIn("> box", self.convert(source)[1])
        self.ocr_returns([])
        self.assertNotIn("![", self.convert(source)[1])

    def test_flat_art_is_kept_when_ocr_fails(self):
        self.enter(mock.patch("doc2md.ocr.available", return_value=True))
        self.enter(mock.patch("doc2md.ocr.read_images", return_value={}))
        result, markdown = self.convert(fixtures.docx(self.tmp / "notes.docx", fixtures.text_image("box")))
        self.assertIn("![", markdown)
        self.assertEqual(result.warnings, ["Could not read text in 1 image"])

    def test_image_names_may_hold_spaces_and_brackets(self):
        self.ocr_returns(column("words"))
        self.save("my chart (1).png", fixtures.text_image("INVOICE"))
        result, markdown = self.convert(fixtures.html(self.tmp / "page.html", '<img src="my chart (1).png" title="t">'))
        self.assertEqual((result.images, result.warnings), (1, []))
        self.assertIn("](images/image-", markdown)

    def test_images_that_cannot_be_opened_are_named(self):
        body = '<p>Text</p><img alt="Sketch" src="data:image/svg+xml;base64,PHN2Zy8+"><img src="gone.png">'
        result, markdown = self.convert(fixtures.html(self.tmp / "page.html", body))
        self.assertEqual(result.warnings, ["Could not open 2 images: Sketch, gone.png"])
        self.assertIn("<!-- doc2md: Could not open 2 images: Sketch, gone.png -->", markdown)

    def test_images_with_the_same_name_are_told_apart_or_reported(self):
        self.ocr_returns(column("words"))
        images = {"ch1/fig.png": fixtures.text_image("ONE"), "ch2/fig.png": fixtures.text_image("TWO")}
        by_folder = {f"ch{n}.xhtml": f'<img src="ch{n}/fig.png">' for n in (1, 2)}
        result, _ = self.convert(fixtures.epub(self.tmp / "clear.epub", by_folder, images))
        self.assertEqual((result.images, result.warnings), (2, []))
        ambiguous = {f"ch{n}/page.xhtml": '<img src="fig.png">' for n in (1, 2)}
        result, _ = self.convert(fixtures.epub(self.tmp / "unclear.epub", ambiguous, images))
        self.assertEqual((result.images, result.warnings), (0, ["Could not open 2 images: fig.png"]))

    def test_hyphens_in_typed_text_are_untouched(self):
        content = "Section Alpha-\nIntroduction\n\nfoo- bar"
        (self.tmp / "notes.txt").write_text(content)
        self.assertEqual(self.convert(self.tmp / "notes.txt")[1], content + "\n")

    def test_html_images_come_from_data_or_the_same_folder_only(self):
        self.ocr_returns(column("words"))
        site = self.tmp / "site"
        site.mkdir()
        self.save("secret.png", fixtures.flowchart())
        self.save("site/local.png", fixtures.flowchart())
        embedded = fixtures.data_uri(fixtures.text_image("INVOICE"))
        source = fixtures.html(
            site / "page.html",
            f'<h1>Hi</h1><img src="{embedded}"><img src="local.png"><img src="../secret.png"><img src="https://x.org/a.png">',
        )
        result, markdown = self.convert(source)
        self.assertEqual(result.images, 2)
        self.assertIn("(../secret.png)", markdown)
        self.assertIn("(https://x.org/a.png)", markdown)

    def test_email(self):
        self.ocr_returns(column("TOTAL 777"))
        _, markdown = self.convert(fixtures.email(self.tmp / "message.eml", fixtures.text_image("TOTAL 777")))
        for part in ("# Quarterly numbers", "**From:** ana@example.com", "**Attachments:** notes.txt", "**1200**"):
            self.assertIn(part, markdown)
        self.assertEqual(markdown.count("](images/"), 1)
        self.assertLess(markdown.index("> TOTAL 777"), markdown.index("Regards"))

    def test_attachments_are_read_after_the_message(self):
        message = EmailMessage()
        message["Subject"] = "Rates"
        message.set_content("See attached.")
        forwarded = EmailMessage()
        forwarded["Subject"] = "Earlier"
        forwarded.set_content("Old words")
        message.add_attachment(b"Name;Price\nRent;1200\n", "text", "csv", filename="rates.csv")
        message.add_attachment(b"Name;Price\nRent;1300\n", "text", "csv", filename="rates.csv")
        message.add_attachment(b"\x00", "application", "octet-stream", filename="data.bin")
        message.add_attachment(forwarded)
        (self.tmp / "rates.eml").write_bytes(message.as_bytes())
        result, markdown = self.convert(self.tmp / "rates.eml")
        self.assertIn("See attached.\n\n# rates.csv\n\n| Name | Price |\n| --- | --- |\n| Rent | 1200 |\n\n# 2. rates.csv", markdown)
        self.assertIn("# attached message.eml\n\n# Earlier\n\nOld words", markdown)
        self.assertEqual(result.warnings, ["data.bin: skipped because the format is not supported"])

    def test_a_zipped_email_keeps_its_subject(self):
        self.ocr_returns(column("TOTAL 777"))
        fixtures.email(self.tmp / "message.eml", fixtures.text_image("TOTAL 777"))
        with zipfile.ZipFile(self.tmp / "mail.zip", "w") as archive:
            archive.write(self.tmp / "message.eml", "message.eml")
        self.assertIn("# message.eml\n\n# Quarterly numbers", self.convert(self.tmp / "mail.zip")[1])

    def test_a_broken_inline_picture_is_counted_once(self):
        source = self.tmp / "message.eml"
        fixtures.email(source, fixtures.text_image("TOTAL"))
        content = source.read_bytes()
        source.write_bytes(re.sub(rb"iVBOR[A-Za-z0-9+/=\n]+", b"AAAA\n", content))
        self.assertEqual(self.convert(source)[0].warnings, ["Could not open 1 image: cid:chart"])

    def test_the_same_picture_attached_twice_appears_once(self):
        self.ocr_returns(column("TOTAL 777"))
        source = fixtures.email(self.tmp / "message.eml", fixtures.text_image("TOTAL 777"))
        message = BytesParser(policy=policy.default).parsebytes(source.read_bytes())
        for name in ("one.png", "two.png"):
            message.add_attachment(fixtures.png(fixtures.text_image("AGAIN")), "image", "png", filename=name)
        source.write_bytes(message.as_bytes())
        self.assertEqual(self.convert(source)[1].count("](images/"), 2)

    def test_a_picture_kept_in_one_file_survives_being_decoration_in_another(self):
        self.ocr_returns([])
        fixtures.docx(self.tmp / "notes.docx", fixtures.text_image("box"))
        self.save("banner.png", fixtures.text_image("box"))
        with zipfile.ZipFile(self.tmp / "both.zip", "w") as archive:
            archive.write(self.tmp / "banner.png", "banner.png")
            archive.write(self.tmp / "notes.docx", "notes.docx")
        result, _ = self.convert(self.tmp / "both.zip")
        self.assertEqual(len(list((Path(result.markdown).parent / "images").iterdir())), 1)

    def test_a_screenshot_reads_as_a_page(self):
        self.ocr_returns(column("first line", "second line"))
        _, markdown = self.convert(self.save("My shot.png", fixtures.text_image("x")))
        self.assertRegex(markdown, r"^# My shot\n\n!\[My shot\]\(images/image-\w+\.png\)\n\nfirst line second line\n$")

    def test_a_photo_is_read_but_never_sent(self):
        self.ocr_returns(LABELS)
        _, markdown = self.convert(self.save("street.png", fixtures.gradient_photo()))
        self.assertIn("Middle", markdown)
        self.service.assert_not_called()

    def test_a_zip_reads_every_file_inside_and_names_what_it_could_not(self):
        fixtures.report_pdf(self.tmp / "report.pdf")
        source = self.tmp / "pack.zip"
        with zipfile.ZipFile(source, "w") as archive:
            archive.write(self.tmp / "report.pdf", "papers/report.pdf")
            for name in ("a.txt", "b.txt", "c.txt"):
                archive.writestr(name, "same words")
            archive.writestr("data.bin", "junk")
            archive.writestr("broken.pdf", "junk")
        result, markdown = self.convert(source)
        self.assertIn("# papers/report.pdf\n\n<!-- page 1 -->\n\n# Section A", markdown)
        self.assertNotIn("ANNUAL REVIEW", markdown)
        self.assertEqual(markdown.count("same words"), 3)
        self.assertEqual([warning.split(":")[0] for warning in result.warnings], ["data.bin", "broken.pdf"])

    def test_text_formats(self):
        for name, content, expected in (("a.csv", "region,units\nNorth,12\n", "| North | 12 |"), ("b.txt", "plain", "plain")):
            (self.tmp / name).write_text(content)
            self.assertIn(expected, self.convert(self.tmp / name)[1])

    def test_a_folder_becomes_one_file(self):
        folder = self.tmp / "Course pack"
        (folder / "readings").mkdir(parents=True)
        (folder / ".hidden").mkdir()
        (folder / "syllabus.txt").write_text("Week one")
        (folder / "readings" / "one.html").write_text("<p>Chapter one</p>")
        (folder / "readings" / "data.bin").write_bytes(b"junk")
        (folder / ".hidden" / "secret.txt").write_text("not this")
        result, markdown = self.convert(folder)
        self.assertEqual(Path(result.markdown).name, "Course pack.md")
        self.assertIn("# readings/one.html\n\nChapter one\n\n# syllabus.txt\n\nWeek one", markdown)
        self.assertEqual(result.warnings, ["readings/data.bin: skipped because the format is not supported"])
        self.assertNotIn("not this", markdown)

    def test_a_folder_with_nothing_to_read_is_refused(self):
        (self.tmp / "empty").mkdir()
        with self.assertRaisesRegex(ConversionError, "no documents"):
            self.convert(self.tmp / "empty")

    def test_a_workbook_keeps_its_tables_and_names_what_it_lost(self):
        self.save("logo.png", fixtures.gradient_photo())
        result, markdown = self.convert(fixtures.workbook(self.tmp / "book.xlsx", self.tmp / "logo.png"))
        self.assertIn("## Budget\n\nQ1 budget\n\n| Item | Cost | Share | Due |\n| --- | --- | --- | --- |\n| Rent | 1200.5 | 7.5% | 2026-03-01 |\n| A\\|B | 3 |", markdown)
        self.assertIn("![Budget picture 1](images/", markdown)
        self.assertIn("## Notes (hidden)\n\nhello", markdown)
        self.assertEqual([warning.split(".")[0] for warning in result.warnings], [
            "Sheet Budget: 1 chart not converted",
            "Sheet Budget: 1 formula without a saved result, first at B6",
            "Sheet Big: chart not converted",
        ])

    def test_delimited_text_keeps_every_cell(self):
        for name, content in (("a.csv", "Name;Mark\nMuñoz;7,5\nAna;9;late\n"), ("b.tsv", "Name\tMark\nMuñoz\t7,5\nAna\t9\tlate\n")):
            for encoding in ("utf-8", "cp1252", "utf-8-sig"):
                (self.tmp / name).write_bytes(content.encode(encoding))
                with self.subTest(name=name, encoding=encoding):
                    self.assertEqual(
                        self.convert(self.tmp / name)[1],
                        "| Name | Mark |  |\n| --- | --- | --- |\n| Muñoz | 7,5 |  |\n| Ana | 9 | late |\n",
                    )

    def test_old_text_encodings(self):
        for encoding, text in (("cp1252", "Año nuevo, niño: “sí”"), ("cp1251", "Привет, как дела сегодня"), ("shift_jis", "これは日本語の文章です。今日は天気がいい。")):
            (self.tmp / "old.txt").write_bytes(text.encode(encoding))
            with self.subTest(text=text):
                self.assertEqual(self.convert(self.tmp / "old.txt")[1], f"{text}\n")

    def test_a_table_without_a_header_uses_its_first_row(self):
        rows = "<table><tr><td>Day</td><td>Class</td></tr><tr><td>Mon</td><td>Ballet</td></tr></table>"
        _, markdown = self.convert(fixtures.html(self.tmp / "table.html", rows))
        self.assertEqual(markdown, "| Day | Class |\n| --- | --- |\n| Mon | Ballet |\n")

    @unittest.skipUnless(shutil.which("textutil"), "needs macOS")
    def test_formats_macos_reads(self):
        page = fixtures.html(self.tmp / "page.html", '<p>Some <b>bold</b> <a href="https://example.com/a">link</a></p><ul><li>one</li></ul>')
        for kind in ("rtf", "odt", "doc", "webarchive"):
            subprocess.run(["textutil", "-convert", kind, page], check=True)
            with self.subTest(kind=kind):
                _, markdown = self.convert(self.tmp / f"page.{kind}")
                self.assertIn("Some **bold**", markdown)
                self.assertRegex(markdown, r"(?m)^\* one$")

    @unittest.skipUnless(shutil.which("sips"), "needs macOS")
    def test_iphone_photos(self):
        self.ocr_returns(column("first line"))
        shot = self.save("shot.png", fixtures.text_image("x"))
        subprocess.run(["sips", "-s", "format", "heic", shot, "--out", self.tmp / "shot.heic"], check=True, capture_output=True)
        self.assertIn("first line", self.convert(self.tmp / "shot.heic")[1])

    def test_other_systems_are_told_what_to_do(self):
        (self.tmp / "old.rtf").write_text("{\\rtf1 hi}")
        with mock.patch("doc2md.macos.shutil.which", return_value=None), self.assertRaisesRegex(ConversionError, "needs macOS"):
            self.convert(self.tmp / "old.rtf")

    def test_unknown_formats_are_refused(self):
        (self.tmp / "data.bin").write_bytes(b"\x00\x01")
        with self.assertRaises(ConversionError):
            self.convert(self.tmp / "data.bin")


class Destinations(Isolated):
    def write(self, name, content="text"):
        path = self.tmp / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(content)
        return path

    def test_each_document_owns_a_folder(self):
        sources = [self.write(name) for name in ("a/report.txt", "a/report.md", "b/report.txt")]
        outputs = [Path(self.convert(source)[0].markdown).relative_to(self.tmp / "out") for source in sources]
        self.assertEqual(list(map(str, outputs)), ["report/report.md", "report-md/report.md", "report-txt/report.md"])

    def test_converting_again_overwrites_in_place(self):
        source = self.write("report.txt", "old")
        first, _ = self.convert(source)
        source.write_text("new")
        second, markdown = self.convert(source)
        self.assertEqual((first.markdown, markdown), (second.markdown, "new\n"))

    def test_an_md_output_keeps_its_images_beside_it(self):
        self.ocr_returns([])
        output = self.tmp / "My notes.md"
        _, markdown = self.convert(self.save("shot.png", fixtures.flowchart()), output=output)
        self.assertIn("](My%20notes_images/", markdown)
        self.assertTrue((self.tmp / "My notes_images").is_dir())
        self.assertTrue((self.tmp / "My notes_report.json").is_file())

    def test_the_source_is_never_overwritten(self):
        source = self.write("notes.md", "original")
        with self.assertRaises(ConversionError):
            self.convert(source, output=source)
        self.assertEqual(source.read_text(), "original")

    def test_the_report_records_the_result(self):
        result, _ = self.convert(self.write("notes.txt"))
        report = json.loads((Path(result.markdown).parent / "report.json").read_text())
        self.assertEqual(report["markdown"], result.markdown)
