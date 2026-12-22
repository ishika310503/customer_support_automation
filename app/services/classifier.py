"""AI ticket classification and prioritisation."""

import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from app.config import get_settings
from app.models import Priority
from app.services.llm import LLM, LLMError

logger = logging.getLogger(__name__)

CATEGORIES = ["billing", "technical", "account", "shipping", "product_question", "feedback", "other"]
SENTIMENTS = ["positive", "neutral", "negative", "angry"]
PRIORITY_ORDER = [Priority.LOW, Priority.MEDIUM, Priority.HIGH, Priority.URGENT]
SLA = {
    Priority.URGENT: timedelta(hours=1),
    Priority.HIGH: timedelta(hours=4),
    Priority.MEDIUM: timedelta(hours=24),
    Priority.LOW: timedelta(hours=72),
}

ESCALATION_KEYWORDS = {
    "urgent": ["outage", "down", "data loss", "security", "breach", "hacked", "fraud", "can't log in", "cannot log in"],
    "high": ["refund", "charged twice", "double charged", "cancel", "lawyer", "legal", "chargeback", "not working"],
}

CLASSIFICATION_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": CATEGORIES},
        "priority": {"type": "string", "enum": [p.value for p in PRIORITY_ORDER]},
        "sentiment": {"type": "string", "enum": SENTIMENTS},
        "language": {"type": "string", "description": "ISO 639-1 code"},
        "summary": {"type": "string", "description": "One-sentence summary of the issue"},
        "requires_human": {"type": "boolean"},
        "urgency_signals": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["category", "priority", "sentiment", "language", "summary", "requires_human", "urgency_signals"],
    "additionalProperties": False,
}

CLASSIFIER_SYSTEM = """You triage customer support tickets.

Categories: billing, technical, account, shipping, product_question, feedback, other.
Priority:
- urgent: service outage, security/account compromise, data loss, or legal threat
- high: money problems (wrong charges, refunds), a blocked customer, or a very upset customer
- medium: a normal problem or how-to question that needs an answer
- low: feedback, feature requests, general questions with no time pressure
Set requires_human to true when the request needs actions an AI assistant cannot take
(issuing refunds, changing account ownership, legal or security matters) or the customer asks for a person.
List the phrases that drove the priority in urgency_signals."""


@dataclass
class Classification:
    category: str
    priority: str
    sentiment: str
    language: str
    summary: str
    requires_human: bool
    urgency_signals: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _bump(priority: str, to: Priority) -> str:
    return max(priority, to.value, key=lambda p: PRIORITY_ORDER.index(Priority(p)))


def apply_priority_rules(c: Classification, text: str) -> Classification:
    """Deterministic guardrails on top of the model's priority: never lower it, only raise it."""
    lowered = text.lower()
    if any(k in lowered for k in ESCALATION_KEYWORDS["urgent"]):
        c.priority = _bump(c.priority, Priority.URGENT)
    elif any(k in lowered for k in ESCALATION_KEYWORDS["high"]):
        c.priority = _bump(c.priority, Priority.HIGH)
    if c.sentiment == "angry":
        c.priority = _bump(c.priority, Priority.HIGH)
    return c


def heuristic_classify(subject: str, body: str) -> Classification:
    """Keyword fallback used when the LLM is unavailable."""
    text = f"{subject}\n{body}".lower()
    keyword_map = {
        "billing": ["invoice", "charge", "refund", "payment", "billing", "price", "subscription"],
        "technical": ["error", "bug", "crash", "not working", "broken", "down", "outage"],
        "account": ["password", "login", "log in", "account", "email change", "2fa"],
        "shipping": ["delivery", "shipping", "package", "tracking", "order"],
        "feedback": ["suggest", "feature request", "love", "feedback"],
    }
    category = next((cat for cat, kws in keyword_map.items() if any(k in text for k in kws)), "other")
    angry = any(w in text for w in ["furious", "unacceptable", "terrible", "worst", "ridiculous"])
    c = Classification(
        category=category,
        priority=Priority.MEDIUM.value,
        sentiment="angry" if angry else "neutral",
        language="en",
        summary=subject[:200],
        requires_human=True,  # no model judgement available: let a person look
        urgency_signals=["heuristic fallback"],
    )
    return apply_priority_rules(c, text)


async def classify_ticket(llm: LLM, subject: str, body: str) -> Classification:
    settings = get_settings()
    try:
        data = await llm.json_completion(
            system=CLASSIFIER_SYSTEM,
            messages=[{"role": "user", "content": f"<subject>{subject}</subject>\n<body>{body}</body>"}],
            schema=CLASSIFICATION_SCHEMA,
            effort=settings.classification_effort,
            max_tokens=2048,
        )
        c = Classification(**data)
    except (LLMError, TypeError) as exc:
        logger.warning("LLM classification failed, using heuristics: %s", exc)
        return heuristic_classify(subject, body)
    return apply_priority_rules(c, f"{subject}\n{body}")


def sla_due_at(priority: str, created_at: datetime) -> datetime:
    return created_at + SLA[Priority(priority)]
