import json
import logging
import os
from dataclasses import dataclass, field, fields
from importlib import resources
from pathlib import Path

logger = logging.getLogger("doc2md")

DEFAULTS = json.loads(resources.files(__package__).joinpath("defaults.json").read_text("utf-8"))

ACCEPTS = {
    "ocr_engine": lambda v: v in {"auto", "vision", "tesseract"},
    "ocr_languages": lambda v: bool(v.strip("+ ")),
    "output_dir": lambda v: bool(v.strip()),
    "send_pasted_pictures": lambda v: True,
    "vision_daily_budget": lambda v: v > 0,
    "vision_enabled": lambda v: True,
    "vision_hard_cap": lambda v: 1 <= v <= 500,
    "vision_model": lambda v: True,
    "vision_service": lambda v: True,
    "vision_warn_threshold": lambda v: 0 <= v <= 500,
}


def state_dir() -> Path:
    return Path(os.environ.get("DOC2MD_HOME", "~/.config/doc2md")).expanduser()


@dataclass(frozen=True)
class Settings:
    ocr_engine: str = DEFAULTS["ocr_engine"]
    ocr_languages: str = DEFAULTS["ocr_languages"]
    output_dir: str = DEFAULTS["output_dir"]
    send_pasted_pictures: bool = DEFAULTS["send_pasted_pictures"]
    vision_daily_budget: int = DEFAULTS["vision_daily_budget"]
    vision_enabled: bool = DEFAULTS["vision_enabled"]
    vision_hard_cap: int = DEFAULTS["vision_hard_cap"]
    vision_model: str = DEFAULTS["vision_model"]
    vision_service: str = DEFAULTS["vision_service"]
    vision_warn_threshold: int = DEFAULTS["vision_warn_threshold"]
    state: Path = field(default_factory=state_dir)

    @property
    def output_root(self) -> Path:
        return Path(self.output_dir).expanduser()

    @classmethod
    def load(cls, state: Path | None = None) -> "Settings":
        state = state or state_dir()
        path = state / "config.json"
        try:
            stored = json.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            stored = {}
        except (OSError, ValueError) as error:
            logger.warning(f"Could not read {path} ({error}); using defaults. Fix or delete the file.")
            stored = {}
        if not isinstance(stored, dict):
            logger.warning(f"Ignored {path} because it is not a JSON object; using defaults. Fix or delete the file.")
            stored = {}

        known = {f.name for f in fields(cls)} & DEFAULTS.keys()
        accepted = {}
        for name in known & stored.keys():
            value = stored[name]
            if type(value) is type(DEFAULTS[name]) and ACCEPTS[name](value):
                accepted[name] = value
            else:
                logger.warning(f"Ignored invalid setting {name}={value!r} in {path}; using the default value.")
        return cls(state=state, **accepted)
