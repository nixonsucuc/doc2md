import json
from pathlib import Path

from doc2md import Settings
from tests.support import Isolated


class Loading(Isolated):
    def load(self, content):
        state = self.tmp / "state"
        state.mkdir(exist_ok=True)
        (state / "config.json").write_text(content if isinstance(content, str) else json.dumps(content))
        return Settings.load()

    def test_defaults(self):
        self.assertEqual(Settings.load(), Settings())

    def test_stored_values_win(self):
        settings = self.load({"vision_hard_cap": 30, "output_dir": "~/Documents/md", "retired_setting": 1})
        self.assertEqual(settings.vision_hard_cap, 30)
        self.assertEqual(settings.output_root, Path.home() / "Documents" / "md")

    def test_damage_costs_a_preference_not_the_conversion(self):
        for content in ("{{{", "[1, 2]", {"vision_hard_cap": "lots"}, {"vision_hard_cap": 0}, {"ocr_engine": "magic"}):
            with self.assertLogs("doc2md", "WARNING"):
                self.assertEqual(self.load(content), Settings())
