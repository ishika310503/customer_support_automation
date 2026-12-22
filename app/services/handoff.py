"""Human handoff: decide when to escalate and manage the handoff queue."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Handoff, HandoffStatus, Message, MessageRole, Priority, Ticket, TicketStatus, utcnow

HUMAN_REQUEST_PHRASES = [
    "speak to a human", "talk to a human", "real person", "speak to someone", "talk to someone",
    "human agent", "speak to a manager", "talk to a manager", "customer service rep", "live agent",
]

HANDOFF_HOLDING_MESSAGE = (
    "Thanks for your patience. I've passed your request to a member of our support team, "
    "who will pick it up shortly. You don't need to repeat anything; they can see this conversation."
)


def wants_human(text: str) -> bool:
    lowered = text.lower()
    return any(p in lowered for p in HUMAN_REQUEST_PHRASES)


def pre_reply_handoff_reason(*, customer_text: str, priority: str, requires_human: bool) -> str | None:
    """Checked before calling the LLM: cases that always go to a person."""
    if wants_human(customer_text):
        return "Customer asked for a human"
    if requires_human:
        return "Classifier flagged the request as needing a human"
    if priority == Priority.URGENT:
        return "Urgent priority"
    return None


def post_reply_handoff_reason(reply: dict | None, confidence_threshold: float) -> str | None:
    """Checked after the LLM drafts a reply: escalate instead of sending a weak answer."""
    if reply is None:
        return "AI could not generate a reply"
    if reply.get("handoff"):
        return reply.get("handoff_reason") or "AI requested handoff"
    confidence = float(reply.get("confidence", 0.0))
    if confidence < confidence_threshold:
        return f"Low AI confidence ({confidence:.2f})"
    return None


async def create_handoff(session: AsyncSession, ticket: Ticket, reason: str) -> Handoff:
    existing = await session.scalar(
        select(Handoff).where(
            Handoff.ticket_id == ticket.id,
            Handoff.status.in_([HandoffStatus.PENDING, HandoffStatus.CLAIMED]),
        )
    )
    if existing:
        return existing
    handoff = Handoff(ticket_id=ticket.id, reason=reason)
    session.add(handoff)
    ticket.status = TicketStatus.AWAITING_HUMAN
    session.add(Message(ticket_id=ticket.id, role=MessageRole.SYSTEM, content=f"Handed off to human: {reason}"))
    await session.flush()
    return handoff


async def claim_handoff(session: AsyncSession, handoff: Handoff, agent: str) -> Handoff:
    handoff.status = HandoffStatus.CLAIMED
    handoff.agent = agent
    handoff.claimed_at = utcnow()
    ticket = await session.get(Ticket, handoff.ticket_id)
    ticket.status = TicketStatus.HUMAN_ASSIGNED
    ticket.assigned_agent = agent
    await session.flush()
    return handoff


async def complete_open_handoffs(session: AsyncSession, ticket_id: int) -> None:
    rows = await session.execute(
        select(Handoff).where(
            Handoff.ticket_id == ticket_id,
            Handoff.status.in_([HandoffStatus.PENDING, HandoffStatus.CLAIMED]),
        )
    )
    for h in rows.scalars().all():
        h.status = HandoffStatus.COMPLETED
