import unittest
from pathlib import Path

from doc2md.furniture import strip_furniture
from doc2md.layout import reflow
from doc2md.model import Figure, Kind, Page, Unit
from tests.support import column, line, report_page


def scan(*edges, body="body text of this page"):
    reading = [*(line(text, bottom=0.96, width=0.1) for text in edges), *column(body, top=0.8)]
    return Page(facsimile=Figure(Path("scan"), kind=Kind.SCAN, reading=reading), unit=Unit.PAGE)


def typed(*lines):
    return Page(
        text="\n\n".join(text for text, *_ in lines),
        lines=[line(text, bottom=bottom, height=height[0] if height else 0.013) for text, bottom, *height in lines],
        unit=Unit.PAGE,
    )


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

    def test_body_text_that_matches_the_header_stays(self):
        pages = [scan("Overview", body="Overview") for _ in range(3)]
        self.assertEqual(strip(pages)[0][1], "Overview")

    def test_a_header_on_a_page_of_few_lines_goes_and_its_year_is_not_the_page_number(self):
        pages = [
            Page(facsimile=Figure(Path("scan"), kind=Kind.SCAN, reading=report_page(number=number)), unit=Unit.PAGE)
            for number in ("41", "42", "43")
        ]
        for (printed, text), number in zip(strip(pages), ("41", "42", "43")):
            self.assertEqual(printed, number)
            self.assertTrue(text.startswith("## Results by region\n\nRevenue rose"))
            self.assertTrue(text.endswith("for most of it."))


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
        pages = [
            typed(("Annual Review", 0.96), (f"Body {name}", 0.8), (str(number), 0.04))
            for name, number in (("a", 7), ("b", 8), ("c", 9))
        ]
        self.assertEqual(strip(pages), [("7", "Body a"), ("8", "Body b"), ("9", "Body c")])

    def test_a_page_number_above_the_margin_goes_only_if_it_counts_pages(self):
        for step, expected in ((1, ["", "", ""]), (100, ["100", "200", "300"])):
            pages = [typed(("Body", 0.8), (str(number * step), 0.11)) for number in (1, 2, 3)]
            self.assertEqual([text.removeprefix("Body").strip() for _, text in strip(pages)], expected)

    def test_a_year_in_the_header_does_not_hide_the_page_number(self):
        pages = [typed(("Review 2025", 0.96), ("Body", 0.8), (str(number), 0.04)) for number in (7, 8, 9)]
        self.assertEqual(strip(pages), [("7", "Body"), ("8", "Body"), ("9", "Body")])

    def test_numbered_chapters_and_totals_stay(self):
        pages = [
            typed((f"Chapter {number}", 0.93, 0.03), ("Body", 0.8), ("Body", 0.7), (f"Total {number}00", 0.6))
            for number in (1, 2, 3, 4)
        ]
        self.assertEqual(strip(pages)[2], ("", "Chapter 3\n\nBody\n\nBody\n\nTotal 300"))

    def test_a_header_the_parser_already_dropped_does_not_cost_a_heading(self):
        pages = [typed(("Overview", 0.96), ("Overview", 0.8), ("Body", 0.7)) for _ in range(3)]
        for page in pages:
            page.text = "# Overview\n\nBody"
        self.assertEqual(strip(pages)[0], ("", "# Overview\n\nBody"))

    def test_a_footer_does_not_cost_a_heading_with_the_same_words(self):
        pages = [typed(("Overview", 0.8, 0.03), ("Body", 0.7), ("Body", 0.6), ("Overview", 0.04)) for _ in range(3)]
        self.assertEqual(strip(pages)[0][1], "Overview\n\nBody\n\nBody")

    def test_an_underlined_header_goes(self):
        pages = [typed(("Form 9", 0.96), ("Body", 0.7)) for _ in range(3)]
        for page in pages:
            page.text = "<u>Form 9</u>\n\nBody"
        self.assertEqual(strip(pages)[0][1], "Body")

    def test_only_the_line_in_the_margin_goes(self):
        pages = [typed(("Overview", 0.96), ("Overview", 0.8), ("Body", 0.7)) for _ in range(3)]
        self.assertEqual(strip(pages)[0], ("", "Overview\n\nBody"))
