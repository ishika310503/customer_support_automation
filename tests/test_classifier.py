from datetime import datetime, timedelta, timezone

from app.services.classifier import (
    Classification,
    apply_priority_rules,
    classify_ticket,
    heuristic_classify,
    sla_due_at,
)
from app.services.llm import LLMError


def make(priority="low", sentiment="neutral"):
    return Classification("other", priority, sentiment, "en", "s", False, [])


def test_rules_raise_priority_on_keywords():
    assert apply_priority_rules(make(), "Your site is down, total outage").priority == "urgent"
    assert apply_priority_rules(make(), "I want a refund").priority == "high"


def test_rules_never_lower_priority():
    assert apply_priority_rules(make("urgent"), "I want a refund").priority == "urgent"


def test_angry_sentiment_bumps_to_high():
    assert apply_priority_rules(make("low", "angry"), "hello").priority == "high"


def test_heuristic_fallback():
    c = heuristic_classify("Charged twice", "This is unacceptable, refund my payment")
    assert c.category == "billing"
    assert c.sentiment == "angry"
    assert c.priority == "high"
    assert c.requires_human is True


def test_sla_due_at():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert sla_due_at("urgent", t0) == t0 + timedelta(hours=1)
    assert sla_due_at("low", t0) == t0 + timedelta(hours=72)


class FakeLLM:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []

    async def json_completion(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


async def test_classify_uses_llm_then_rules():
    llm = FakeLLM({
        "category": "technical", "priority": "medium", "sentiment": "negative", "language": "en",
        "summary": "Login broken", "requires_human": False, "urgency_signals": [],
    })
    c = await classify_ticket(llm, "Help", "I cannot log in to my account")
    assert c.category == "technical"
    assert c.priority == "urgent"  # "cannot log in" keyword guardrail
    assert llm.calls[0]["schema"]["additionalProperties"] is False


async def test_classify_falls_back_on_llm_error():
    c = await classify_ticket(FakeLLM(error=LLMError("boom")), "Where is my package", "tracking?")
    assert c.category == "shipping"
    assert c.urgency_signals == ["heuristic fallback"]
