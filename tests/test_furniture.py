import unittest
from pathlib import Path

from doc2md.furniture import strip_furniture
from doc2md.layout import reflow
from doc2md.model import Figure, Kind, Page, Unit
from tests.support import column, line, report_page


def scan(*edges, body="body text of this page"):
    reading = [*(line(text, bottom=0.96, width=0.1) for text in edges), *column(body, top=0.8)]
    return Page(facsimile=Figure(Path("scan"), kind=Kind.SCAN, reading=reading), unit=Unit.PAGE)


def typed(body, header=(), footer=()):
    return Page(text=body, header=list(header), footer=list(footer), unit=Unit.PAGE)


def strip(pages):
    strip_furniture(pages)
    return [
        (page.printed_number, reflow(page.facsimile.reading) if page.facsimile else "\n\n".join([*page.header, page.text, *page.footer]))
        for page in pages
    ]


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
    def test_repeated_headers_and_footers_go(self):
        pages = [typed(f"Body {name}", ["Annual Review"], [str(number)]) for name, number in (("a", 7), ("b", 8), ("c", 9))]
        self.assertEqual(strip(pages), [("7", "Body a"), ("8", "Body b"), ("9", "Body c")])

    def test_a_header_that_changes_goes_when_its_number_counts_the_pages(self):
        pages = [typed("Body", [f"{number} {section}"]) for number, section in ((40, "Assets"), (41, "Loans"), (42, "Notes"))]
        self.assertEqual(strip(pages), [("40", "Body"), ("41", "Body"), ("42", "Body")])

    def test_numbers_that_do_not_count_pages_stay(self):
        pages = [typed("Body", footer=[f"Total {number}"]) for number in (300, 200, 100)]
        self.assertEqual([printed for printed, _ in strip(pages)], ["", "", ""])

    def test_a_header_seen_once_stays_in_its_place(self):
        pages = [typed("Body", ["Table 4. Who qualifies"], ["9"]), typed("Body", footer=["10"]), typed("Body", footer=["11"])]
        self.assertEqual(strip(pages)[0], ("9", "Table 4. Who qualifies\n\nBody"))

    def test_a_year_in_the_header_does_not_hide_the_page_number(self):
        pages = [typed("Body", ["Review 2025"], [str(number)]) for number in (7, 8, 9)]
        self.assertEqual(strip(pages), [("7", "Body"), ("8", "Body"), ("9", "Body")])

    def test_a_code_with_leading_zeros_is_not_a_page_number(self):
        pages = [typed("Body", footer=[f"{number}"]) for number in ("0324", "0325", "0326")]
        self.assertEqual([printed for printed, _ in strip(pages)], ["", "", ""])

    def test_styled_headers_match(self):
        pages = [typed("Body", [header]) for header in ("**Form 9**", "Form 9", "<sup>Form 9</sup>")]
        self.assertEqual(strip(pages)[0][1], "Body")

    def test_a_running_head_taken_for_a_heading_goes(self):
        pages = [typed("Body", [f"The Constitution {number}"]) for number in (3, 5, 7)]
        pages.insert(1, typed("# 4 The Constitution\n\nBody"))
        self.assertEqual(strip(pages)[1], ("4", "Body"))

    def test_a_heading_under_its_own_running_head_stays(self):
        pages = [typed("# Overview\n\nBody", ["Overview"]) for _ in range(3)]
        self.assertEqual(strip(pages)[0][1], "# Overview\n\nBody")

    def test_captions_and_totals_that_differ_stay(self):
        pages = [typed("Body", [f"Table {number}. Loans by sector"]) for number in (4, 9, 2)]
        self.assertEqual([page.header for page in pages], [page.header for page in (strip(pages), pages)[1]])

    def test_a_repeated_notice_stays_once(self):
        notice = "This label may not be the latest approved."
        pages = [typed("Body", footer=[notice]) for _ in range(4)]
        self.assertEqual([text.count(notice) for _, text in strip(pages)], [1, 0, 0, 0])

    def test_page_of_pages_goes(self):
        pages = [typed("Body", footer=[f"Page {number} of 31"]) for number in (3, 4, 5)]
        self.assertEqual({text for _, text in strip(pages)}, {"Body"})
