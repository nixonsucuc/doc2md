import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path

from .model import Figure, counted
from .services import Service, ask
from .settings import Settings

logger = logging.getLogger("doc2md")

ERROR_MAX_LENGTH = 200
UNMEASURED_COST = 4500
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
    NO_MODEL = "no_model"
    UNSAFE = "unsafe"
    APPROVAL = "approval"
    CAP = "cap"
    BUDGET = "budget"
    FAILED = "failed"


EXPLANATIONS = {
    Unsent.DISABLED: "diagram descriptions are off",
    Unsent.NO_KEY: "no {service.name} API key is set; add one in Settings or set {service.key_variable}",
    Unsent.NO_MODEL: "no model is chosen for {service.name}; pick one in Settings or with --model",
    Unsent.UNSAFE: "{service.address} is not a service doc2md knows or a safe address; use https://, or http:// on your own network",
    Unsent.APPROVAL: "waiting for your approval; run again with --vision-ok",
    Unsent.CAP: "document limit reached; run again to describe the rest",
    Unsent.BUDGET: "daily limit reached; try again tomorrow or raise it in Settings",
    Unsent.FAILED: "{service.name} did not return a description",
}


@dataclass
class VisionOutcome:
    service: Service
    described: int = 0
    reused: int = 0
    undescribed: int = 0
    undescribed_tokens: int = 0
    reason: Unsent | None = None
    error: str = ""
    tokens: int = 0

    @property
    def explanation(self) -> str:
        explanation = EXPLANATIONS[self.reason].format(service=self.service)
        return f"{explanation} ({self.error})" if self.reason is Unsent.FAILED and self.error else explanation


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


def refusal(service: Service, model: str, wanted: int, settings: Settings, enabled: bool, approved: bool) -> Unsent | None:
    if not enabled:
        return Unsent.DISABLED
    if not service.is_safe:
        return Unsent.UNSAFE
    if service.needs_key and not service.key:
        return Unsent.NO_KEY
    if not model:
        return Unsent.NO_MODEL
    if wanted > settings.vision_warn_threshold and not approved:
        return Unsent.APPROVAL
    return None


def describe(figures: list[Figure], settings: Settings, *, enabled: bool, approved: bool) -> VisionOutcome:
    service = Service.find(settings.vision_service)
    model = settings.vision_model.strip() or service.model
    outcome = VisionOutcome(service)
    cache = DescriptionCache(settings.state, model)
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

    outcome.reason = refusal(service, model, len(pending), settings, enabled, approved)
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
        answer = ask(service, model, PROMPT, figure.path)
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
