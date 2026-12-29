import hashlib
import json
import logging
import os
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path

from .model import Figure, counted
from .settings import Settings

logger = logging.getLogger("doc2md")

ERROR_MAX_LENGTH = 200

PROMPT = (
    "Describe this diagram, infographic, flowchart, or concept map in concise "
    "Markdown. Preserve ALL relationships, hierarchy, labels, and data values. "
    "Use headings, nested lists, or tables as appropriate to represent the "
    "structure. Do NOT describe decorative elements, colors, or styling. "
    "Output ONLY the Markdown description, no preamble."
)


class Unsent(Enum):
    DISABLED = "disabled"
    NO_KEY = "no_key"
    APPROVAL = "approval"
    CAP = "cap"
    BUDGET = "budget"
    FAILED = "failed"


EXPLANATIONS = {
    Unsent.DISABLED: "vision is off",
    Unsent.NO_KEY: "there is no Gemini API key",
    Unsent.APPROVAL: "that many needs your approval (--vision-ok)",
    Unsent.CAP: "the per-document cap was reached",
    Unsent.BUDGET: "today's token budget is spent",
    Unsent.FAILED: "Gemini did not answer",
}


@dataclass
class VisionOutcome:
    described: int = 0
    reused: int = 0
    undescribed: int = 0
    reason: Unsent | None = None
    error: str = ""
    tokens: int = 0

    @property
    def explanation(self) -> str:
        return EXPLANATIONS[self.reason] + (f" ({self.error})" if self.error else "")


class Ledger:
    def __init__(self, state: Path):
        self.path = state / "usage.json"

    def spent_today(self) -> int:
        try:
            entry = json.loads(self.path.read_text("utf-8"))
            return int(entry["tokens"]) if entry["date"] == date.today().isoformat() else 0
        except (OSError, ValueError, KeyError, TypeError):
            return 0

    def record(self, tokens: int) -> None:
        total = self.spent_today() + tokens
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"date": date.today().isoformat(), "tokens": total}), "utf-8")


class DescriptionCache:
    def __init__(self, state: Path, model: str):
        self.folder = state / "descriptions"
        self.salt = f"{model}\n{PROMPT}\n".encode()

    def path(self, image: Path) -> Path:
        return self.folder / f"{hashlib.sha256(self.salt + image.read_bytes()).hexdigest()}.md"

    def get(self, image: Path) -> str:
        try:
            return self.path(image).read_text("utf-8")
        except FileNotFoundError:
            return ""

    def put(self, image: Path, description: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path(image).write_text(description, "utf-8")


def allowance(wanted: int, settings: Settings, spent: int, approved: bool) -> tuple[int, Unsent | None]:
    if wanted > settings.vision_warn_threshold and not approved:
        return 0, Unsent.APPROVAL
    affordable = max(0, settings.vision_daily_budget - spent) // settings.vision_tokens_per_image
    allowed = min(wanted, settings.vision_hard_cap, affordable)
    if allowed == wanted:
        return allowed, None
    return allowed, Unsent.BUDGET if allowed == affordable else Unsent.CAP


def ask_gemini(image: Path, model: str, api_key: str) -> tuple[str, int]:
    from google import genai
    from PIL import Image

    with genai.Client(api_key=api_key) as client, Image.open(image) as opened:
        response = client.models.generate_content(
            model=model, contents=[PROMPT, opened]
        )
    usage = response.usage_metadata
    return (response.text or "").strip(), (usage and usage.total_token_count) or 0


def describe(figures: list[Figure], settings: Settings, *, enabled: bool, approved: bool) -> VisionOutcome:
    outcome = VisionOutcome()
    cache = DescriptionCache(settings.state, settings.vision_model)
    ledger = Ledger(settings.state)

    for figure in figures:
        figure.description = cache.get(figure.path)
    pending = [figure for figure in figures if not figure.description]
    outcome.reused = len(figures) - len(pending)
    if not pending:
        return outcome

    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not enabled:
        allowed, outcome.reason = 0, Unsent.DISABLED
    elif not api_key:
        allowed, outcome.reason = 0, Unsent.NO_KEY
    else:
        allowed, outcome.reason = allowance(len(pending), settings, ledger.spent_today(), approved)

    if allowed:
        estimate = allowed * settings.vision_tokens_per_image
        share = estimate / settings.vision_daily_budget
        logger.info(f"Describing {counted(allowed, 'diagram')}: about {estimate:,} tokens, {share:.0%} of the daily budget")

    for figure in pending[:allowed]:
        try:
            figure.description, tokens = ask_gemini(figure.path, settings.vision_model, api_key)
        except Exception as error:
            outcome.error = (getattr(error, "message", None) or str(error))[:ERROR_MAX_LENGTH]
            continue
        ledger.record(tokens)
        outcome.tokens += tokens
        if figure.description:
            cache.put(figure.path, figure.description)
            outcome.described += 1

    outcome.undescribed = len(pending) - outcome.described
    if outcome.undescribed and outcome.reason is None:
        outcome.reason = Unsent.FAILED
    return outcome
