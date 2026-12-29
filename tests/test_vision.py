import json
from unittest import mock

from tests import fixtures
from tests.support import LABELS, Isolated


class Describing(Isolated):
    def setUp(self):
        super().setUp()
        self.ocr_returns(LABELS)
        images = [fixtures.text_image(f"box {number}") for number in range(3)]
        body = "".join(f'<p>Figure</p><img src="{fixtures.data_uri(image)}">' for image in images)
        self.source = fixtures.html(self.tmp / "three.html", body)

    def spent(self):
        return json.loads((self.tmp / "state" / "usage.json").read_text())["tokens"]

    def outcome(self, **options):
        result, _ = self.convert(self.source, **options)
        return result.diagrams_described, result.diagrams_undescribed, result.undescribed_reason

    def test_diagrams_are_described_in_place_and_billed(self):
        result, markdown = self.convert(self.source)
        self.assertEqual((result.diagrams_described, result.tokens, self.spent()), (3, 6000, 6000))
        self.assertEqual(markdown.count("<!-- diagram described by gemini-3.6-flash -->\n\n## Flow"), 3)

    def test_a_second_run_pays_nothing(self):
        _, first = self.convert(self.source)
        self.gemini.reset_mock()
        result, second = self.convert(self.source, use_vision=False)
        self.gemini.assert_not_called()
        self.assertEqual((result.diagrams_reused, result.tokens, second), (3, 0, first))

    def test_no_vision_sends_nothing_and_says_so(self):
        self.assertEqual(self.outcome(use_vision=False), (0, 3, "disabled"))
        self.configure(vision_enabled=False)
        self.assertEqual(self.outcome(), (0, 3, "disabled"))
        self.gemini.assert_not_called()

    def test_no_key_sends_nothing_and_says_so(self):
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            self.assertEqual(self.outcome(), (0, 3, "no_key"))
        self.gemini.assert_not_called()

    def test_many_diagrams_wait_for_approval(self):
        self.configure(vision_warn_threshold=2)
        self.assertEqual(self.outcome(), (0, 3, "approval"))
        self.assertEqual(self.outcome(approve_vision=True), (3, 0, None))

    def test_approval_does_not_lift_the_cap(self):
        self.configure(vision_warn_threshold=1, vision_hard_cap=2)
        self.assertEqual(self.outcome(approve_vision=True), (2, 1, "cap"))

    def test_the_next_run_picks_up_where_the_budget_ran_out(self):
        self.configure(vision_daily_budget=6000)
        self.assertEqual(self.outcome(), (2, 1, "budget"))
        self.configure(vision_daily_budget=250_000)
        result, _ = self.convert(self.source)
        self.assertEqual((result.diagrams_reused, result.diagrams_described), (2, 1))

    def test_spending_stops_when_answers_cost_more_than_expected(self):
        self.configure(vision_daily_budget=8040)
        self.gemini.return_value = ("## Flow", 9000)
        self.assertEqual(self.outcome(), (1, 2, "budget"))

    def test_the_same_diagram_twice_is_paid_for_once(self):
        source = fixtures.repeated_diagram_pdf(self.tmp / "twice.pdf")
        result, markdown = self.convert(source)
        self.gemini.assert_called_once()
        self.assertEqual((result.diagrams_described, result.diagrams_reused, result.diagrams_undescribed), (1, 1, 0))
        self.assertEqual(markdown.count("## Flow"), 2)

    def test_a_diagram_left_out_is_named_in_the_markdown_after_every_other_warning(self):
        self.source.write_text(self.source.read_text().replace("</body>", '<img src="gone.png"></body>'))
        result, markdown = self.convert(self.source, use_vision=False)
        self.assertEqual(result.warnings, ["1 image could not be opened: gone.png", "3 diagrams not described: vision is off"])
        self.assertTrue(markdown.endswith("<!-- doc2md: 3 diagrams not described: vision is off -->\n"))

    def test_yesterdays_spending_is_forgotten(self):
        self.configure(vision_daily_budget=8040)
        state = self.tmp / "state"
        state.mkdir()
        (state / "usage.json").write_text('{"date": "2020-01-01", "tokens": 8040}')
        self.assertEqual(self.outcome(), (3, 0, None))
        self.assertEqual(self.spent(), 6000)

    def test_one_failure_keeps_the_rest_and_the_ocr_text(self):
        self.gemini.side_effect = [("## Flow", 2000), RuntimeError("quota"), ("", 500)]
        result, markdown = self.convert(self.source)
        self.assertEqual((result.diagrams_undescribed, result.undescribed_reason), (2, "failed"))
        self.assertIn("quota", result.warnings[0])
        self.assertEqual(self.spent(), 2500)
        self.assertEqual(markdown.count("**Text in image:**"), 2)
