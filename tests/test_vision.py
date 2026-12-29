import json
from unittest import mock

from doc2md.services import Answer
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
        self.assertEqual(markdown.count("<!-- diagram described by model-test -->\n\n## Flow"), 3)

    def test_a_second_run_pays_nothing(self):
        _, first = self.convert(self.source)
        self.service.reset_mock()
        result, second = self.convert(self.source, use_vision=False)
        self.service.assert_not_called()
        self.assertEqual((result.diagrams_reused, result.tokens, second), (3, 0, first))

    def test_no_vision_sends_nothing_and_says_so(self):
        self.assertEqual(self.outcome(use_vision=False), (0, 3, "disabled"))
        self.configure(vision_enabled=False)
        self.assertEqual(self.outcome(), (0, 3, "disabled"))
        self.service.assert_not_called()

    def test_no_key_sends_nothing_and_says_so(self):
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            self.assertEqual(self.outcome(), (0, 3, "no_key"))
        self.service.assert_not_called()

    def test_many_diagrams_wait_for_approval(self):
        self.configure(vision_warn_threshold=2)
        self.assertEqual(self.outcome(), (0, 3, "approval"))
        self.assertEqual(self.outcome(approve_vision=True), (3, 0, None))

    def test_approval_does_not_lift_the_cap(self):
        self.configure(vision_warn_threshold=1, vision_hard_cap=2)
        self.assertEqual(self.outcome(approve_vision=True), (2, 1, "cap"))

    def test_the_next_run_picks_up_where_the_budget_ran_out(self):
        self.configure(vision_daily_budget=6500)
        self.assertEqual(self.outcome(), (2, 1, "budget"))
        self.configure(vision_daily_budget=250_000)
        result, _ = self.convert(self.source)
        self.assertEqual((result.diagrams_reused, result.diagrams_described), (2, 1))

    def test_spending_stops_when_answers_cost_more_than_expected(self):
        self.configure(vision_daily_budget=14_000)
        self.service.return_value = Answer("## Flow", 9000, "model-test")
        self.assertEqual(self.outcome(), (1, 2, "budget"))

    def test_the_same_diagram_twice_is_paid_for_once(self):
        source = fixtures.repeated_diagram_pdf(self.tmp / "twice.pdf")
        result, markdown = self.convert(source)
        self.service.assert_called_once()
        self.assertEqual((result.diagrams_described, result.diagrams_reused, result.diagrams_undescribed), (1, 1, 0))
        self.assertEqual(markdown.count("## Flow"), 2)

    def test_a_diagram_left_out_is_named_in_the_markdown_after_every_other_warning(self):
        self.source.write_text(self.source.read_text().replace("</body>", '<img src="gone.png"></body>'))
        result, markdown = self.convert(self.source, use_vision=False)
        self.assertEqual(result.warnings, ["Could not open 1 image: gone.png", "3 diagrams not described: diagram descriptions are off"])
        self.assertTrue(markdown.endswith("<!-- doc2md: 3 diagrams not described: diagram descriptions are off -->\n"))

    def test_yesterdays_spending_is_forgotten(self):
        self.configure(vision_daily_budget=9000)
        state = self.tmp / "state"
        state.mkdir()
        (state / "usage.json").write_text('{"date": "2020-01-01", "tokens": 9000}')
        self.assertEqual(self.outcome(), (3, 0, None))
        self.assertEqual(self.spent(), 6000)

    def test_one_failure_keeps_the_rest_and_the_ocr_text(self):
        self.service.side_effect = [Answer("## Flow", 2000, "m"), Answer(problem="quota"), Answer("", 500, "m")]
        result, markdown = self.convert(self.source)
        self.assertEqual((result.diagrams_undescribed, result.undescribed_reason), (2, "failed"))
        self.assertIn("quota", result.warnings[0])
        self.assertEqual(self.spent(), 2500)
        self.assertEqual(markdown.count("**Text in image:**"), 2)

    def test_two_failures_in_a_row_stop_the_rest(self):
        self.service.return_value = Answer(problem="model retired")
        self.assertEqual(self.outcome(), (0, 3, "failed"))
        self.assertEqual(self.service.call_count, 2)

    def test_empty_answers_count_as_failures_and_say_why(self):
        self.service.return_value = Answer(problem="backend overload")
        result, _ = self.convert(self.source)
        self.assertEqual(self.service.call_count, 2)
        self.assertIn("backend overload", result.warnings[0])

    def test_answers_without_a_cost_do_not_lower_the_estimate(self):
        before, _ = self.convert(self.source, use_vision=False)
        self.service.return_value = Answer(problem="backend overload")
        after, _ = self.convert(self.source)
        self.assertEqual(after.undescribed_tokens, before.undescribed_tokens)

    def test_a_past_failure_is_not_blamed_for_the_cap(self):
        self.configure(vision_hard_cap=2)
        self.service.side_effect = [Answer(problem="busy"), Answer("## Flow", 2000, "m")]
        result, _ = self.convert(self.source)
        self.assertEqual(result.warnings, ["2 diagrams not described: document limit reached; run again to describe the rest"])

    def test_the_estimate_follows_what_diagrams_really_cost(self):
        self.service.return_value = Answer("## Flow", 20_000, "m")
        self.convert(self.source)
        source = fixtures.html(self.tmp / "new.html", f'<img src="{fixtures.data_uri(fixtures.text_image("new"))}">')
        result, _ = self.convert(source, use_vision=False)
        self.assertGreater(result.undescribed_tokens, 12_000)

    def test_a_blank_key_is_no_key(self):
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "  "}):
            self.assertEqual(self.outcome(), (0, 3, "no_key"))

    def test_a_service_reads_only_its_own_key(self):
        self.configure(vision_service="openrouter")
        self.assertEqual(self.outcome(), (0, 3, "no_key"))
        with mock.patch.dict("os.environ", {"OPENROUTER_API_KEY": "sk-or"}):
            self.assertEqual(self.outcome(), (3, 0, None))
        service, model, *_ = self.service.call_args.args
        self.assertEqual((service.name, service.key_variable), ("OpenRouter", "OPENROUTER_API_KEY"))
        self.assertIn("latest", model)

    def test_a_service_of_your_own_needs_a_model_but_no_key(self):
        self.configure(vision_service="http://localhost:11434/v1/")
        self.assertEqual(self.outcome(), (0, 3, "no_model"))
        self.configure(vision_model="llava")
        self.assertEqual(self.outcome(), (3, 0, None))
        self.assertEqual(self.service.call_args.args[0].address, "http://localhost:11434/v1")

    def test_nothing_is_sent_to_an_address_that_is_not_safe(self):
        for address in ("http://example.com/v1", "http://8.8.8.8/v1", "gogle", "ftp://localhost/v1", "http://[bad", ""):
            self.configure(vision_service=address, vision_model="m")
            self.assertEqual(self.outcome(), (0, 3, "unsafe"), address)
        self.service.assert_not_called()
