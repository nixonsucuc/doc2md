import io
import json
from contextlib import redirect_stderr, redirect_stdout

from doc2md.cli import main
from tests import fixtures
from tests.support import Isolated


class CommandLine(Isolated):
    def run_cli(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([*map(str, arguments), "--output", str(self.tmp / "out")])
        return code, out.getvalue(), err.getvalue()

    def test_stdout_is_only_the_path(self):
        code, out, err = self.run_cli(fixtures.report_pdf(self.tmp / "report.pdf"))
        self.assertEqual((code, out), (0, f"{self.tmp}/out/report.md\n"))
        self.assertIn("4 page(s)", err)

    def test_one_bad_file_does_not_stop_the_others(self):
        (self.tmp / "bad.pdf").write_bytes(b"junk")
        code, out, _ = self.run_cli(self.tmp / "bad.pdf", self.tmp / "missing.pdf", fixtures.html(self.tmp / "ok.html", "hi"), "--json")
        bad, missing, good = map(json.loads, out.splitlines())
        self.assertEqual(code, 1)
        self.assertIn("error", bad)
        self.assertIn("error", missing)
        self.assertEqual(good["markdown"], f"{self.tmp}/out/ok/ok.md")
