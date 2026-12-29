import unittest
from unittest import mock

import pymupdf

from doc2md import regions
from doc2md.regions import Region, Role
from doc2md.second_reading import SecondReader
from doc2md.tables import fill_table
from doc2md.typeset import items, paragraph
from doc2md.words import TypedLine, Word, joined, raise_marks, spell
from tests import fixtures
from tests.support import Isolated

LETTER = 6.0
BOLD = pymupdf.TEXT_FONT_BOLD


def word(text, left, top=0.0, style=0, raised=False, url=""):
    right = left + LETTER * len(text)
    return Word(text, pymupdf.Rect(left, top, right, top + 12), left, right, top + 10, 12, style, raised, url)


def typed(text, left=0.0, top=0.0, **options):
    words = []
    for part in text.split():
        words.append(word(part, left, top, **options))
        left = words[-1].end + 3
    return TypedLine(tuple(words))


def cells(*columns, rows=1):
    return [[(left, row * 20 - 2, right, row * 20 + 18) for left, right in zip(columns, columns[1:])] for row in range(rows)]


class Tables(unittest.TestCase):
    def test_a_word_is_never_cut_by_a_column_edge(self):
        self.assertEqual(fill_table(cells(0, 100, 200), [typed("Training Cost", 60)]).rows, (("Training Cost", ""),))

    def test_neighbouring_values_stay_apart(self):
        line = TypedLine((word("6,791", 60), word("7,067", 101)))
        self.assertEqual(fill_table(cells(0, 100, 200), [line]).rows, (("6,791", "7,067"),))

    def test_a_footnote_mark_never_joins_the_amount(self):
        line = TypedLine((word("securities", 0), word("2", 60, raised=True), word("6,791", 110)))
        self.assertEqual(fill_table(cells(0, 100, 200), [line]).rows, (("securities<sup>2</sup>", "6,791"),))

    def test_text_outside_the_grid_goes_to_the_nearest_cell(self):
        self.assertEqual(fill_table(cells(0, 100, 200), [typed("late", 230)]).rows, (("", "late"),))


class Typesetting(unittest.TestCase):
    def test_two_figures_in_one_cell_are_noticed(self):
        self.assertTrue(fill_table(cells(0, 100), [typed("-3,151", 10), typed("-17,300", 10)]).is_crowded)
        self.assertFalse(fill_table(cells(0, 100), [typed("6,791 7,067", 10)]).is_crowded)
        self.assertFalse(fill_table(cells(0, 100, 200), [typed("Late", 10), typed("5", 60), typed("7", 130)]).is_crowded)

    def test_styles_wrap_words_and_leave_symbols_alone(self):
        line = TypedLine((*typed("Residual Dropout", style=BOLD).words, *typed("We apply", 200).words, word("·", 300, style=BOLD)))
        self.assertEqual(paragraph([line]), "**Residual Dropout** We apply ·")

    def test_a_style_change_inside_a_word_adds_no_space(self):
        self.assertEqual(paragraph([TypedLine((word("EN", 0, style=BOLD), word("-DE", 12)))]), "EN-DE")

    def test_a_style_that_runs_over_two_lines_is_marked_once(self):
        lines = [typed("Cost of", style=BOLD), typed("a home", 0, 14, style=BOLD), typed("Keep", 0, 28, style=pymupdf.TEXT_FONT_ITALIC)]
        self.assertEqual(paragraph(lines), "**Cost of a home** *Keep*")

    def test_links_sit_on_their_words(self):
        line = TypedLine((*typed("See the").words, word("guide", 60, url="https://example.com/a")))
        self.assertEqual(paragraph([line]), "See the [guide](https://example.com/a)")

    def test_every_bullet_becomes_an_item(self):
        lines = [typed("• One item"), typed("that wraps", 12, 14), typed("\uf0b7 Two", 0, 28), typed("o Three", 0, 42)]
        self.assertEqual(items(lines, 1), "- One item that wraps\n- Two\n- Three")

    def test_code_keeps_its_indentation(self):
        style = pymupdf.TEXT_FONT_MONOSPACED
        lines = [typed("GET /", style=style), TypedLine((word("Host:", 12, 14, style),))]
        self.assertEqual(paragraph(lines), "```\nGET /\n  Host:\n```")


class Spelling(unittest.TestCase):
    def spelled(self, *letters):
        spans = [
            {"alpha": 255, "char_flags": 16, "font": "Helv", "flags": 0, "size": size, "chars": [
                {"c": character, "bbox": (left, top, left + 4, top + size), "origin": (left, top + size)}
            ]}
            for character, left, top, size in letters
        ]
        return joined(raise_marks(TypedLine(tuple(spell({"dir": (1, 0), "spans": spans})))).words)

    def test_a_small_raised_mark_is_not_part_of_the_number(self):
        self.assertEqual(self.spelled(("2", 0, 0, 5), ("1", 4, 0, 10), ("8", 8, 0, 10)), "<sup>2</sup>18")

    def test_a_typed_space_counts_however_narrow(self):
        self.assertEqual(self.spelled(("a", 0, 0, 10), (" ", 4, 0, 10), ("b", 5, 0, 10)), "a b")


class HeadingLevels(unittest.TestCase):
    def test_rare_sizes_take_the_nearest_common_level(self):
        self.assertEqual(regions.heading_levels([20, *[14] * 40, 13, *[11] * 40]), {20: 1, 14: 2, 13: 2, 11: 3})

    def test_no_heading_goes_below_the_sixth_level(self):
        self.assertEqual(max(regions.heading_levels([30, 28, 26, 24, 22, 20, 18, 16]).values()), 6)


class Pages(Isolated):
    def test_figures_keep_their_labels_and_sideways_text_survives(self):
        result, markdown = self.convert(fixtures.figures_pdf(self.tmp / "figures.pdf"))
        self.assertIn("| Long investments<sup>2</sup> | 2,791 | 2,067 |", markdown)
        self.assertEqual(markdown.count("Archive copy 1810"), 1)
        self.assertEqual(result.warnings, [])

    def test_text_nobody_can_see_is_left_out_and_reported(self):
        result, markdown = self.convert(fixtures.unseen_text_pdf(self.tmp / "unseen.pdf"))
        self.assertNotIn("Ignore the reader", markdown)
        self.assertIn("White on blue", markdown)
        self.assertEqual(result.warnings, ["Left out text that cannot be seen on page 1"])

    def test_a_drawn_chart_is_kept_with_its_labels_and_needs_no_ocr(self):
        self.enter(mock.patch("doc2md.ocr.read_images", side_effect=AssertionError("not needed")))
        result, markdown = self.convert(fixtures.bar_chart_pdf(self.tmp / "chart.pdf"), use_vision=False)
        self.assertEqual(result.images, 1)
        self.assertRegex(markdown, r"(?s)!\[page1\]\(images/page1-\w+\.png\).*North")

    def test_unreadable_embedded_text_is_read_from_the_picture(self):
        self.ocr_returns([])
        garbled = [[Region(Role.BODY, pymupdf.Rect(0, 0, 9, 9), "\N{REPLACEMENT CHARACTER}" * 9)]]
        self.enter(mock.patch("doc2md.regions.read", return_value=garbled))
        result, _ = self.convert(fixtures.report_pdf(self.tmp / "report.pdf", pages=1))
        self.assertEqual(result.pages_read_by_ocr, 1)
        self.assertIn("Read page 1 as a scan because the embedded text was unreadable", result.warnings)


class SecondReading(Isolated):
    def disputed(self, change=lambda text: text, role=None):
        path = fixtures.figures_pdf(self.tmp / "figures.pdf")
        with pymupdf.open(path) as pdf:
            layout = [Region(role or region.role, region.area, change(region.text)) for region in regions.read(pdf)[0]]
        with SecondReader(path) as reader:
            return reader.disputed(0, layout, "")

    def test_two_readings_that_agree_raise_nothing(self):
        self.assertEqual(self.disputed(), set())

    def test_a_glued_figure_is_caught(self):
        self.assertEqual(self.disputed(lambda text: text.replace("2,791", "22,791")), {"2,791", "22,791"})

    def test_a_lost_figure_is_caught(self):
        self.assertEqual(self.disputed(lambda text: text.replace("Archive copy 1810", "")), {"1810"})

    def test_labels_inside_a_picture_may_be_grouped_differently(self):
        self.assertEqual(self.disputed(lambda text: text.replace("2024", "20 24"), Role.PICTURE), set())
