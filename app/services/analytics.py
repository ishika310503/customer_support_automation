"""Support analytics aggregated in PostgreSQL, cached in Redis."""

import json
from datetime import timedelta

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Handoff, HandoffStatus, KBDocument, Ticket, TicketStatus, utcnow

CACHE_KEY = "analytics:summary"


async def _group_count(session: AsyncSession, column) -> dict[str, int]:
    rows = await session.execute(select(column, func.count()).group_by(column))
    return {str(k): v for k, v in rows.all() if k is not None}


async def compute_summary(session: AsyncSession) -> dict:
    total = await session.scalar(select(func.count(Ticket.id))) or 0
    resolved_by = await _group_count(session, Ticket.resolved_by)
    resolved_total = sum(resolved_by.values())
    handed_off = await session.scalar(select(func.count(func.distinct(Handoff.ticket_id)))) or 0

    avg_first_response = await session.scalar(
        select(func.avg(func.extract("epoch", Ticket.first_response_at - Ticket.created_at))).where(
            Ticket.first_response_at.is_not(None)
        )
    )
    avg_resolution = await session.scalar(
        select(func.avg(func.extract("epoch", Ticket.resolved_at - Ticket.created_at))).where(
            Ticket.resolved_at.is_not(None)
        )
    )
    avg_confidence = await session.scalar(select(func.avg(Ticket.ai_confidence)))
    # Tickets the AI answered itself: an AI reply was sent and the ticket was never handed off.
    has_handoff = select(Handoff.id).where(Handoff.ticket_id == Ticket.id).exists()
    ai_answered = await session.scalar(
        select(func.count(Ticket.id)).where(Ticket.first_response_at.is_not(None), ~has_handoff)
    ) or 0

    since = utcnow() - timedelta(days=13)
    day = func.date_trunc("day", Ticket.created_at).label("day")
    daily_rows = await session.execute(
        select(day, func.count()).where(Ticket.created_at >= since).group_by(day).order_by(day)
    )
    by_day = {d.date().isoformat(): n for d, n in daily_rows.all()}
    daily = []
    for i in range(14):
        d = (since + timedelta(days=i)).date().isoformat()
        daily.append({"date": d, "tickets": by_day.get(d, 0)})

    return {
        "total_tickets": total,
        "open_tickets": await session.scalar(
            select(func.count(Ticket.id)).where(Ticket.status != TicketStatus.RESOLVED)
        ) or 0,
        "pending_handoffs": await session.scalar(
            select(func.count(Handoff.id)).where(Handoff.status == HandoffStatus.PENDING)
        ) or 0,
        "sla_breaches": await session.scalar(select(func.count(Ticket.id)).where(Ticket.sla_breached)) or 0,
        "kb_documents": await session.scalar(select(func.count(KBDocument.id))) or 0,
        "by_status": await _group_count(session, Ticket.status),
        "by_category": await _group_count(session, Ticket.category),
        "by_priority": await _group_count(session, Ticket.priority),
        "by_sentiment": await _group_count(session, Ticket.sentiment),
        "resolved_by": resolved_by,
        "ai_answered": ai_answered,
        "ai_answered_rate": round(ai_answered / total, 3) if total else None,
        "ai_resolution_rate": round(resolved_by.get("ai", 0) / resolved_total, 3) if resolved_total else None,
        "handoff_rate": round(handed_off / total, 3) if total else None,
        "avg_first_response_seconds": round(float(avg_first_response), 1) if avg_first_response else None,
        "avg_resolution_hours": round(float(avg_resolution) / 3600, 2) if avg_resolution else None,
        "avg_ai_confidence": round(float(avg_confidence), 3) if avg_confidence else None,
        "daily_tickets": daily,
        "generated_at": utcnow().isoformat(),
    }


async def get_summary(session: AsyncSession, redis: Redis, refresh: bool = False) -> dict:
    if not refresh:
        cached = await redis.get(CACHE_KEY)
        if cached:
            return json.loads(cached)
    summary = await compute_summary(session)
    await redis.set(CACHE_KEY, json.dumps(summary), ex=get_settings().analytics_cache_seconds)
    return summary
