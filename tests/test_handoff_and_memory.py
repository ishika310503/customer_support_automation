from app.services.handoff import post_reply_handoff_reason, pre_reply_handoff_reason, wants_human
from app.services.memory import to_claude_messages


def test_wants_human():
    assert wants_human("Can I please speak to a human?")
    assert not wants_human("How do I reset my password?")


def test_pre_reply_reasons():
    kw = dict(priority="medium", requires_human=False)
    assert pre_reply_handoff_reason(customer_text="talk to a manager now", **kw) == "Customer asked for a human"
    assert pre_reply_handoff_reason(customer_text="hi", priority="urgent", requires_human=False) == "Urgent priority"
    assert pre_reply_handoff_reason(customer_text="hi", priority="low", requires_human=True)
    assert pre_reply_handoff_reason(customer_text="hi", **kw) is None


def test_post_reply_reasons():
    assert post_reply_handoff_reason(None, 0.6) == "AI could not generate a reply"
    assert post_reply_handoff_reason({"handoff": True, "handoff_reason": "Needs refund"}, 0.6) == "Needs refund"
    assert post_reply_handoff_reason({"handoff": False, "confidence": 0.3}, 0.6).startswith("Low AI confidence")
    assert post_reply_handoff_reason({"handoff": False, "confidence": 0.9}, 0.6) is None


def test_to_claude_messages_maps_and_merges():
    turns = [
        {"role": "ai", "content": "orphan assistant turn"},
        {"role": "customer", "content": "Hi"},
        {"role": "customer", "content": "Anyone there?"},
        {"role": "system", "content": "internal note"},
        {"role": "agent", "content": "Hello, Jamie here"},
        {"role": "customer", "content": "Thanks"},
    ]
    msgs = to_claude_messages(turns)
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[0]["content"] == "Hi\n\nAnyone there?"
    assert msgs[1]["content"].startswith("[Human agent]")
