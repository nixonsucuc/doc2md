import unittest
from pathlib import Path

from doc2md.furniture import strip_furniture
from doc2md.layout import reflow
from doc2md.model import Figure, Kind, Page, Unit
from tests.support import column, line


def scan(*edges, body="body text of this page"):
    reading = [*(line(text, bottom=0.96, width=0.1) for text in edges), *column(body, top=0.8)]
    return Page(facsimile=Figure(Path("scan"), kind=Kind.SCAN, reading=reading), unit=Unit.PAGE)


def strip(pages):
    strip_furniture(pages)
    return [(page.printed_number, page.text or reflow(page.facsimile.reading)) for page in pages]


class ScannedPages(unittest.TestCase):
    def test_a_repeated_header_goes_and_its_number_is_kept(self):
        pages = [scan(f"{number} Parallel Lives") for number in (48, 49, 51)]
        self.assertEqual(strip(pages), [(n, "body text of this page") for n in ("48", "49", "51")])

    def test_two_pages_prove_nothing(self):
        self.assertIn("Parallel Lives", strip([scan("Parallel Lives"), scan("Parallel Lives")])[0][1])

    def test_a_heading_seen_once_stays(self):
        pages = [scan("MAKE YOU LAUGH"), *(scan("Parallel Lives") for _ in range(3))]
        self.assertIn("MAKE YOU LAUGH", strip(pages)[0][1])

    def test_a_full_width_line_stays_however_often_it_repeats(self):
        pages = [Page(facsimile=Figure(Path("scan"), reading=column("closing words", "x", top=0.05)), unit=Unit.PAGE) for _ in range(4)]
        self.assertTrue(all("closing words" in text for _, text in strip(pages)))


class PrintedNumbers(unittest.TestCase):
    def numbers(self, *printed):
        return [number for number, _ in strip([scan(text) for text in printed])]

    def test_misread_numbers_are_dropped(self):
        self.assertEqual(self.numbers("93", "97", "1101", "103", "104"), ["93", "97", "", "103", "104"])

    def test_roman_numerals_count(self):
        self.assertEqual(self.numbers("ix", "xi", "xiv"), ["ix", "xi", "xiv"])

    def test_words_made_of_roman_letters_do_not(self):
        self.assertEqual(self.numbers("Civil Mix", "Civil Mix", "Civil Mix"), ["", "", ""])

    def test_a_chapter_number_is_not_a_page_number(self):
        self.assertEqual(self.numbers(*["Chapter 1"] * 4, *["Chapter 2"] * 4), [""] * 8)


class TextPages(unittest.TestCase):
    def test_repeated_first_and_last_lines_go(self):
        pages = [Page(text=f"Annual Review\n\nBody {name}\n\n{number}", unit=Unit.PAGE) for name, number in (("a", 7), ("b", 8), ("c", 9))]
        self.assertEqual(strip(pages), [("7", "Body a"), ("8", "Body b"), ("9", "Body c")])
