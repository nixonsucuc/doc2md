import json
from unittest import mock

from doc2md import vision
from doc2md.vision import Answer
from tests import fixtures
from tests.support import LABELS, Isolated

ASK_GEMINI = vision.ask_gemini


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
        self.assertEqual(markdown.count("<!-- diagram described by gemini-test -->\n\n## Flow"), 3)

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
        self.configure(vision_daily_budget=6500)
        self.assertEqual(self.outcome(), (2, 1, "budget"))
        self.configure(vision_daily_budget=250_000)
        result, _ = self.convert(self.source)
        self.assertEqual((result.diagrams_reused, result.diagrams_described), (2, 1))

    def test_spending_stops_when_answers_cost_more_than_expected(self):
        self.configure(vision_daily_budget=14_000)
        self.gemini.return_value = Answer("## Flow", 9000, "gemini-test")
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
        self.gemini.side_effect = [Answer("## Flow", 2000, "m"), RuntimeError("quota"), Answer("", 500, "m")]
        result, markdown = self.convert(self.source)
        self.assertEqual((result.diagrams_undescribed, result.undescribed_reason), (2, "failed"))
        self.assertIn("quota", result.warnings[0])
        self.assertEqual(self.spent(), 2500)
        self.assertEqual(markdown.count("**Text in image:**"), 2)

    def test_two_failures_in_a_row_stop_the_rest(self):
        self.gemini.side_effect = RuntimeError("model retired")
        self.assertEqual(self.outcome(), (0, 3, "failed"))
        self.assertEqual(self.gemini.call_count, 2)

    def test_empty_answers_count_as_failures_and_say_why(self):
        self.gemini.return_value = Answer(problem="backend overload")
        result, _ = self.convert(self.source)
        self.assertEqual(self.gemini.call_count, 2)
        self.assertIn("backend overload", result.warnings[0])

    def test_answers_without_a_cost_do_not_lower_the_estimate(self):
        before, _ = self.convert(self.source, use_vision=False)
        self.gemini.return_value = Answer(problem="backend overload")
        after, _ = self.convert(self.source)
        self.assertEqual(after.undescribed_tokens, before.undescribed_tokens)

    def test_a_past_failure_is_not_blamed_for_the_cap(self):
        self.configure(vision_hard_cap=2)
        self.gemini.side_effect = [RuntimeError("busy"), Answer("## Flow", 2000, "m")]
        result, _ = self.convert(self.source)
        self.assertEqual(result.warnings, ["2 diagrams not described: document limit reached; run again to describe the rest"])

    def test_the_estimate_follows_what_diagrams_really_cost(self):
        self.gemini.return_value = Answer("## Flow", 20_000, "m")
        self.convert(self.source)
        source = fixtures.html(self.tmp / "new.html", f'<img src="{fixtures.data_uri(fixtures.text_image("new"))}">')
        result, _ = self.convert(source, use_vision=False)
        self.assertGreater(result.undescribed_tokens, 12_000)

    def test_a_blank_key_is_no_key(self):
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "  "}):
            self.assertEqual(self.outcome(), (0, 3, "no_key"))


class Request(Isolated):
    def send(self, image_name="diagram.png"):
        path = self.save(image_name, fixtures.flowchart())
        with mock.patch("google.genai.Client") as client:
            create = client.return_value.__enter__.return_value.interactions.create
            create.return_value = mock.Mock(output_text=" ## Flow\n", usage=mock.Mock(total_tokens=1500), model="gemini-x-9", errors=None)
            answer = ASK_GEMINI(path, "gemini-latest", "key")
        return answer, create.call_args.kwargs

    def test_google_is_told_not_to_store_it(self):
        self.assertIs(self.send()[1]["store"], False)

    def test_the_answer_names_the_model_that_wrote_it(self):
        self.assertEqual(self.send()[0], Answer("## Flow", 1500, "gemini-x-9"))

    def test_formats_gemini_does_not_read_are_sent_as_png(self):
        for name, mime_type in (("a.png", "image/png"), ("a.webp", "image/webp"), ("a.bmp", "image/png")):
            self.assertEqual(self.send(name)[1]["input"][1]["mime_type"], mime_type)

    def test_errors_are_reduced_to_what_google_said(self):
        error = RuntimeError("Error code: 404 - {...}")
        error.body = {"error": {"message": "Model 'old' not found."}}
        self.assertEqual(vision.explain(error), "Model 'old' not found.")
        error.body = [error.body]
        self.assertEqual(vision.explain(error), "Model 'old' not found.")
        self.assertEqual(vision.explain(RuntimeError("no network")), "no network")
        error.body = {"error": {"message": None}}
        self.assertEqual(vision.explain(error), "Error code: 404 - {...}")
