import unittest

from doc2md.layout import reflow, rejoin_wrapped_words, vocabulary
from doc2md.model import Table
from tests.support import column, line, report_page


class Paragraphs(unittest.TestCase):
    def test_wrapped_lines_join(self):
        self.assertEqual(reflow(column("the cat sat", "on the mat")), "the cat sat on the mat")

    def test_a_wide_gap_separates(self):
        lines = [*column("first para", "still first"), line("second para", bottom=0.83)]
        self.assertEqual(reflow(lines), "first para still first\n\nsecond para")

    def test_an_indent_separates(self):
        lines = [*column("first para", "still first"), line("second para", left=0.14, bottom=0.86)]
        self.assertEqual(reflow(lines), "first para still first\n\nsecond para")

    def test_an_indented_quote_stays_whole(self):
        lines = [*column("lead in"), *column("quoted one", "quoted two", "quoted three", top=0.88, left=0.14)]
        self.assertEqual(reflow(lines), "lead in\n\nquoted one quoted two quoted three")

    def test_columns_keep_the_order_the_engine_read_them_in(self):
        lines = [*column("left top", "left bottom"), *column("right top", "right bottom", left=0.55)]
        self.assertEqual(reflow(lines), "left top left bottom\n\nright top right bottom")

    def test_nothing_reads_as_nothing(self):
        self.assertEqual(reflow([]), "")


class Headings(unittest.TestCase):
    def under(self, heading):
        return reflow([heading, *column("body text here", "and more of it", top=0.84)])

    def test_isolated_capitals(self):
        self.assertTrue(self.under(line("BREATHING", bottom=0.90, width=0.12)).startswith("## BREATHING\n"))

    def test_larger_type(self):
        self.assertTrue(self.under(line("The Ceiling", bottom=0.90, width=0.12, height=0.02)).startswith("## The Ceiling\n"))

    def test_a_sentence_fragment_is_not_one(self):
        self.assertNotIn("##", self.under(line('like saying "yes."', bottom=0.90, width=0.10, height=0.02)))

    def test_a_full_width_line_is_not_one(self):
        self.assertNotIn("##", self.under(line("ORIENTAL THRUST OR CIRCLING", bottom=0.90, height=0.02)))

    def test_slightly_taller_body_text_is_not_one(self):
        self.assertNotIn("##", self.under(line("Attitudes of the head", bottom=0.90, width=0.12, height=0.015)))

    def test_a_title_on_a_page_of_few_lines(self):
        _, *body, _ = report_page()
        for lines in (report_page(), body):
            self.assertIn("## Results by region\n\nRevenue rose", reflow(lines))

    def test_a_large_label_over_other_labels_is_not_one(self):
        label = line("MatMul", bottom=0.60, width=0.09, height=0.015)
        labels = column("SoftMax", "Scale", top=0.56, pitch=0.04, width=0.06)
        self.assertNotIn("##", reflow([*column(*["a line of body text"] * 6), label, *labels]))

    def test_a_large_line_close_to_the_next_is_not_one(self):
        body = column(*["a full line of body text on the page"] * 4)
        opening = line("Wide opening words", bottom=0.92, width=0.30, height=0.015)
        self.assertNotIn("##", reflow([opening, *body]))


class Lists(unittest.TestCase):
    def test_numbers_are_kept(self):
        self.assertEqual(reflow(column("88. first step", "89. second step")), "88. first step\n\n89. second step")

    def test_bullets_are_normalised(self):
        self.assertEqual(reflow(column("• alpha", "▪ beta")), "- alpha\n\n- beta")

    def test_a_hanging_indent_stays_in_its_item(self):
        lines = [line("89. reaching right", left=0.168, bottom=0.90), line("over the shoulder", left=0.24, bottom=0.88)]
        self.assertEqual(reflow(lines), "89. reaching right over the shoulder")

    def test_a_number_split_from_its_text_is_rejoined(self):
        lines = [line("91.", left=0.171, bottom=0.900, width=0.03), line("Shift the rib cage", left=0.219, bottom=0.896)]
        self.assertEqual(reflow(lines), "91. Shift the rib cage")

    def test_a_year_does_not_open_a_list(self):
        self.assertEqual(reflow(column("it was", "1998 was the year")), "it was 1998 was the year")


class Tables(unittest.TestCase):
    def test_a_table_sits_between_its_paragraphs(self):
        table = Table((("Region", "Growth"), ("North", "12%")))
        self.assertEqual(
            reflow([*column("before"), table, *column("after", top=0.5)]),
            "before\n\n| Region | Growth |\n| --- | --- |\n| North | 12% |\n\nafter",
        )

    def test_an_empty_table_is_nothing(self):
        self.assertEqual(reflow([*column("before"), Table(())]), "before")

    def test_cells_cannot_break_the_grid(self):
        self.assertIn("| a\\|b c |  |", reflow([Table((("a|b\nc",), ("d", "e")))]))


class WrappedWords(unittest.TestCase):
    def rejoin(self, text, *elsewhere):
        return rejoin_wrapped_words(text, vocabulary([text, *elsewhere]))

    def test_a_split_word_is_rejoined(self):
        self.assertEqual(self.rejoin("given that familiar- ity, I am"), "given that familiarity, I am")

    def test_a_compound_used_elsewhere_keeps_its_hyphen(self):
        self.assertEqual(self.rejoin("an attention- based model", "attention-based"), "an attention-based model")

    def test_two_words_used_elsewhere_make_a_compound(self):
        self.assertEqual(self.rejoin("sequence- aligned", "a sequence", "is aligned"), "sequence-aligned")

    def test_a_proper_compound_keeps_its_hyphen(self):
        self.assertEqual(self.rejoin("Franco- American"), "Franco-American")

    def test_a_longer_compound_keeps_its_hyphens(self):
        self.assertEqual(self.rejoin("English- to-German"), "English-to-German")

    def test_suspended_hyphens_and_dashes_are_untouched(self):
        for text in ("pre- and post-war", "pre- y posguerra", "the 1990s - and then", "- item one", "A- team", "```\nfoo-\nbar\n```"):
            self.assertEqual(self.rejoin(text), text)
