"""Background worker (arq on Redis).

Run with:  arq app.worker.WorkerSettings
"""

import logging
from datetime import timedelta

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import or_, select

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import KBDocument, Message, MessageRole, Priority, Ticket, TicketStatus, utcnow
from app.services import rag
from app.services.embeddings import build_embedder
from app.services.llm import build_llm
from app.services.memory import ConversationMemory
from app.services.support_agent import SupportAgent

logger = logging.getLogger(__name__)
settings = get_settings()


async def startup(ctx: dict) -> None:
    logging.basicConfig(level=logging.INFO)
    await init_db()
    ctx["embedder"] = build_embedder()
    ctx["agent"] = SupportAgent(build_llm(), ctx["embedder"], ConversationMemory(ctx["redis"]))


async def process_ticket(ctx: dict, ticket_id: int) -> None:
    """Classify (first message), retrieve knowledge, and reply or hand off."""
    async with SessionLocal() as session:
        await ctx["agent"].handle_customer_message(session, ticket_id)


async def index_kb_document(ctx: dict, document_id: int) -> int:
    async with SessionLocal() as session:
        doc = await session.get(KBDocument, document_id)
        if doc is None:
            return 0
        count = await rag.index_document(session, ctx["embedder"], doc)
        logger.info("Indexed KB document %s into %s chunks", document_id, count)
        return count


async def check_sla_breaches(ctx: dict) -> int:
    """Escalate tickets whose SLA expired before a first response or before a human picked them up."""
    now = utcnow()
    async with SessionLocal() as session:
        rows = await session.execute(
            select(Ticket).where(
                Ticket.sla_breached.is_(False),
                Ticket.sla_due_at < now,
                Ticket.status != TicketStatus.RESOLVED,
                or_(Ticket.first_response_at.is_(None), Ticket.status == TicketStatus.AWAITING_HUMAN),
            )
        )
        tickets = rows.scalars().all()
        for t in tickets:
            t.sla_breached = True
            t.priority = Priority.URGENT
            session.add(Message(ticket_id=t.id, role=MessageRole.SYSTEM, content="SLA breached: escalated to urgent"))
        await session.commit()
    if tickets:
        logger.warning("SLA breached on %s tickets", len(tickets))
    return len(tickets)


async def auto_resolve_stale(ctx: dict) -> int:
    """Close AI-answered tickets where the customer has not replied for N hours."""
    cutoff = utcnow() - timedelta(hours=settings.auto_resolve_after_hours)
    async with SessionLocal() as session:
        rows = await session.execute(
            select(Ticket).where(Ticket.status == TicketStatus.AI_RESPONDED, Ticket.updated_at < cutoff)
        )
        tickets = rows.scalars().all()
        for t in tickets:
            t.status = TicketStatus.RESOLVED
            t.resolved_by = "ai"
            t.resolved_at = utcnow()
            session.add(
                Message(ticket_id=t.id, role=MessageRole.SYSTEM, content="Auto-resolved: no customer reply")
            )
        await session.commit()
    return len(tickets)


class WorkerSettings:
    functions = [process_ticket, index_kb_document]
    cron_jobs = [
        cron(check_sla_breaches, minute=set(range(0, 60, 5))),
        cron(auto_resolve_stale, minute={30}),
    ]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_tries = 3
    job_timeout = 600
