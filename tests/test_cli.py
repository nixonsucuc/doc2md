import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from doc2md.cli import ERASE_LINE, PREPARING, main, show_preparing
from doc2md.services import Service
from tests import fixtures
from tests.support import LABELS, Isolated


class CommandLine(Isolated):
    def run_cli(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([*map(str, arguments), "--output", str(self.tmp / "out")])
        return code, out.getvalue(), err.getvalue()

    def test_stdout_is_only_the_path(self):
        code, out, err = self.run_cli(fixtures.report_pdf(self.tmp / "report.pdf"))
        self.assertEqual((code, out), (0, f"{self.tmp}/out/report.md\n"))
        self.assertIn("4 pages", err)

    def test_a_limit_on_diagrams_is_obeyed(self):
        self.ocr_returns(LABELS)
        source = fixtures.html(self.tmp / "one.html", f'<img src="{fixtures.data_uri(fixtures.flowchart())}">')
        self.run_cli(source, "--max-vision", 0)
        self.run_cli(source, "--no-vision")
        with self.assertRaises(SystemExit):
            self.run_cli(source, "--max-vision=-1")
        self.service.assert_not_called()
        self.run_cli(source, "--max-vision", 1)
        self.service.assert_called_once()

    def test_several_files_get_a_folder_each_whatever_they_are_called(self):
        sources = [self.tmp / "a.md.txt", self.tmp / "b.txt"]
        for source in sources:
            source.write_text("words")
        _, out, _ = self.run_cli(*sources)
        self.assertEqual(out, f"{self.tmp}/out/a.md/a.md.md\n{self.tmp}/out/b/b.md\n")

    def test_one_bad_file_does_not_stop_the_others(self):
        (self.tmp / "bad.pdf").write_bytes(b"junk")
        code, out, _ = self.run_cli(self.tmp / "bad.pdf", self.tmp / "missing.pdf", fixtures.html(self.tmp / "ok.html", "hi"), "--json")
        bad, missing, good = map(json.loads, out.splitlines())
        self.assertEqual(code, 1)
        self.assertIn("error", bad)
        self.assertIn("error", missing)
        self.assertEqual(good["markdown"], f"{self.tmp}/out/ok/ok.md")

    def test_another_service_does_not_inherit_the_model_chosen_for_the_first(self):
        state = self.tmp / "state"
        state.mkdir()
        (state / "config.json").write_text('{"vision_model": "gemini-x"}')
        source = fixtures.drawn_diagram_pdf(self.tmp / "map.pdf")
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-or"}):
            for options, model in (
                ((), "gemini-x"),
                (("--service", "openrouter"), Service.find("openrouter").model),
                (("--service", "openrouter", "-m", "other"), "other"),
            ):
                self.run_cli(source, *options)
                self.assertEqual(self.service.call_args.args[1], model)

    def first_scan(self, *arguments):
        def read(paths, engine, languages, state, on_preparing, on_not_starting):
            on_preparing(True)
            on_preparing(False)
            return {path: LABELS for path in paths}

        self.enter(mock.patch("doc2md.ocr.available", return_value=True))
        self.enter(mock.patch("doc2md.ocr.read_images", read))
        return self.run_cli(self.save("scan.png", fixtures.text_image("INVOICE 4250")), "--no-vision", *arguments)

    def test_a_first_scan_explains_the_wait_and_keeps_stdout_clean(self):
        for arguments in ((), ("--json",)):
            _, out, err = self.first_scan(*arguments)
            self.assertEqual(len(out.splitlines()), 1)
            self.assertEqual(err.count(PREPARING), 1)

    def test_scripts_can_ask_when_the_wait_starts_and_ends(self):
        _, out, err = self.first_scan("--json", "--progress")
        started, ended, result = map(json.loads, out.splitlines())
        self.assertEqual((started["preparing"], ended["preparing"]), (True, False))
        self.assertIn("markdown", result)
        self.assertNotIn(PREPARING, err)

    def test_the_explanation_is_erased_from_a_terminal(self):
        terminal = io.StringIO()
        terminal.isatty = lambda: True
        with redirect_stderr(terminal):
            show_preparing(True)
            show_preparing(False)
        self.assertEqual(terminal.getvalue(), PREPARING + ERASE_LINE)

    def test_converting_leaves_nothing_else_behind(self):
        home = self.tmp / "home"
        home.mkdir()
        source = fixtures.html(self.tmp / "page.html", "<h1>Hello</h1>")
        environment = {"HOME": str(home), "TMPDIR": str(home), "PATH": os.environ["PATH"]}
        subprocess.run([sys.executable, "-m", "doc2md", source, "--no-vision"], env=environment, check=True, capture_output=True)
        written = {path.relative_to(home).as_posix() for path in home.rglob("*") if path.is_file()}
        self.assertEqual(written, {"Downloads/doc2md/page/page.md", "Downloads/doc2md/page/report.json"})
