import base64
import hashlib
import io
import json
import logging
import os
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path

from PIL import Image

from .model import Figure, counted
from .settings import Settings

logger = logging.getLogger("doc2md")

ERROR_MAX_LENGTH = 200
API_WITH_LATEST_ALIASES = "v1beta"
THINKING_LEVEL = "high"
REQUEST_TIMEOUT = 300
UNMEASURED_COST = 4500
UPLOADABLE = {"JPEG", "PNG", "WEBP"}
FAILURES_BEFORE_STOPPING = 2

PROMPT = (
    "Describe this diagram, chart or map in concise Markdown for a reader who cannot see it. "
    "Keep every label, number and relationship. "
    "List every arrow once, one per line, as `FROM → TO`, or `FROM → TO: label` if it has one; "
    "the arrowhead marks TO, so check which end carries it. "
    "Put charts and grids in tables. Use headings and nested lists for hierarchy. "
    "Leave out colours, styling and decoration. "
    "Output only the Markdown."
)


class Unsent(Enum):
    DISABLED = "disabled"
    NO_KEY = "no_key"
    APPROVAL = "approval"
    CAP = "cap"
    BUDGET = "budget"
    FAILED = "failed"


EXPLANATIONS = {
    Unsent.DISABLED: "diagram descriptions are off",
    Unsent.NO_KEY: "no Gemini API key is set; add one in Settings or set GEMINI_API_KEY",
    Unsent.APPROVAL: "waiting for your approval; run again with --vision-ok",
    Unsent.CAP: "document limit reached; run again to describe the rest",
    Unsent.BUDGET: "daily limit reached; try again tomorrow or raise it in Settings",
    Unsent.FAILED: "Gemini did not return a description",
}


@dataclass
class VisionOutcome:
    described: int = 0
    reused: int = 0
    undescribed: int = 0
    undescribed_tokens: int = 0
    reason: Unsent | None = None
    error: str = ""
    tokens: int = 0

    @property
    def explanation(self) -> str:
        return EXPLANATIONS[self.reason] + (f" ({self.error})" if self.reason is Unsent.FAILED and self.error else "")


class Ledger:
    def __init__(self, state: Path):
        self.path = state / "usage.json"

    def read(self) -> dict[str, int | str]:
        try:
            entry = json.loads(self.path.read_text("utf-8"))
            return {"date": str(entry["date"]), "tokens": int(entry["tokens"]),
                    "typical_cost": int(entry.get("typical_cost") or UNMEASURED_COST)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {"date": "", "tokens": 0, "typical_cost": UNMEASURED_COST}

    def spent_today(self) -> int:
        entry = self.read()
        return entry["tokens"] if entry["date"] == date.today().isoformat() else 0

    def typical_cost(self) -> int:
        return self.read()["typical_cost"]

    def record(self, tokens: int) -> None:
        if tokens <= 0:
            return
        entry = {
            "date": date.today().isoformat(),
            "tokens": self.spent_today() + tokens,
            "typical_cost": (3 * self.typical_cost() + tokens) // 4,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(entry), "utf-8")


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


@dataclass(frozen=True)
class Answer:
    text: str = ""
    tokens: int = 0
    model: str = ""
    problem: str = ""


def ask_gemini(image: Path, model: str, api_key: str) -> Answer:
    from google import genai

    data, mime_type = uploadable(image)
    options = {"api_version": API_WITH_LATEST_ALIASES, "timeout": REQUEST_TIMEOUT * 1000}
    with genai.Client(api_key=api_key, http_options=options) as client:
        interaction = client.interactions.create(
            model=model,
            input=[
                {"type": "text", "text": PROMPT},
                {"type": "image", "data": base64.b64encode(data).decode(), "mime_type": mime_type},
            ],
            generation_config={"thinking_level": THINKING_LEVEL},
            store=False,
        )
    tokens = (interaction.usage and interaction.usage.total_tokens) or 0
    problem = next((error.message for error in interaction.errors or [] if error.message), "")
    return Answer((interaction.output_text or "").strip(), tokens, interaction.model or model, problem)


def uploadable(image: Path) -> tuple[bytes, str]:
    with Image.open(image) as opened:
        if opened.format in UPLOADABLE:
            return image.read_bytes(), opened.get_format_mimetype()
        buffer = io.BytesIO()
        opened.convert("RGB").save(buffer, "PNG")
        return buffer.getvalue(), "image/png"


def explain(error: Exception) -> str:
    body = getattr(error, "body", None)
    if isinstance(body, list) and body:
        body = body[0]
    try:
        message = body["error"]["message"]
    except (KeyError, TypeError):
        message = None
    return message if isinstance(message, str) and message else str(error)


def refusal(wanted: int, settings: Settings, enabled: bool, api_key: str, approved: bool) -> Unsent | None:
    if not enabled:
        return Unsent.DISABLED
    if not api_key:
        return Unsent.NO_KEY
    if wanted > settings.vision_warn_threshold and not approved:
        return Unsent.APPROVAL
    return None


def describe(figures: list[Figure], settings: Settings, *, enabled: bool, approved: bool) -> VisionOutcome:
    outcome = VisionOutcome()
    cache = DescriptionCache(settings.state, settings.vision_model)
    ledger = Ledger(settings.state)

    pending: dict[Path, list[Figure]] = {}
    for figure in figures:
        figure.description = cache.get(figure.path)
        if figure.description:
            outcome.reused += 1
        else:
            pending.setdefault(cache.path(figure.path), []).append(figure)
    if not pending:
        return outcome

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    outcome.reason = refusal(len(pending), settings, enabled, api_key, approved)
    waiting = [] if outcome.reason else list(pending.values())
    if waiting:
        logger.info(f"Describing up to {counted(min(len(waiting), settings.vision_hard_cap), 'diagram')}")

    failures = 0
    for sent, (figure, *copies) in enumerate(waiting):
        if sent == settings.vision_hard_cap:
            outcome.reason = Unsent.CAP
            break
        if ledger.spent_today() + ledger.typical_cost() > settings.vision_daily_budget:
            outcome.reason = Unsent.BUDGET
            break
        try:
            answer = ask_gemini(figure.path, settings.vision_model, api_key)
        except Exception as error:
            answer = Answer(problem=explain(error))
        ledger.record(answer.tokens)
        outcome.tokens += answer.tokens
        if answer.text:
            description = f"<!-- diagram described by {answer.model} -->\n\n{answer.text}"
            cache.put(figure.path, description)
            outcome.described += 1
            outcome.reused += len(copies)
            for same in (figure, *copies):
                same.description = description
            failures = 0
            continue
        outcome.error = " ".join(answer.problem.split())[:ERROR_MAX_LENGTH] or outcome.error
        failures += 1
        if failures == FAILURES_BEFORE_STOPPING:
            break

    outcome.undescribed = sum(not figure.description for figure in figures)
    outcome.undescribed_tokens = ledger.typical_cost() * sum(not figure.description for figure, *_ in pending.values())
    if outcome.undescribed and outcome.reason is None:
        outcome.reason = Unsent.FAILED
    return outcome
