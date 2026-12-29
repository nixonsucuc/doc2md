import io
import json
from contextlib import redirect_stderr, redirect_stdout

from doc2md.cli import main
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
        self.gemini.assert_not_called()
        self.run_cli(source, "--max-vision", 1)
        self.gemini.assert_called_once()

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
