"""Conversation memory.

Short-term: the last N turns of a ticket in a Redis list (fast, expiring).
Long-term:  PostgreSQL is the source of truth; Redis is rebuilt from it on a miss,
            and summaries of the customer's earlier tickets give cross-ticket context.
"""

import json

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Message, MessageRole, Ticket


def _key(ticket_id: int) -> str:
    return f"conv:{ticket_id}"


class ConversationMemory:
    def __init__(self, redis: Redis) -> None:
        settings = get_settings()
        self.redis = redis
        self.window = settings.memory_window
        self.ttl = settings.memory_ttl_seconds

    async def append(self, ticket_id: int, role: str, content: str) -> None:
        key = _key(ticket_id)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.rpush(key, json.dumps({"role": role, "content": content}))
            pipe.ltrim(key, -self.window, -1)
            pipe.expire(key, self.ttl)
            await pipe.execute()

    async def history(self, session: AsyncSession, ticket_id: int) -> list[dict]:
        raw = await self.redis.lrange(_key(ticket_id), 0, -1)
        if raw:
            return [json.loads(r) for r in raw]
        # Cache miss: rebuild from the database.
        rows = await session.execute(
            select(Message).where(Message.ticket_id == ticket_id).order_by(Message.id.desc()).limit(self.window)
        )
        turns = [{"role": m.role, "content": m.content} for m in reversed(rows.scalars().all())]
        for t in turns:
            await self.append(ticket_id, t["role"], t["content"])
        return turns

    async def clear(self, ticket_id: int) -> None:
        await self.redis.delete(_key(ticket_id))


async def customer_history(session: AsyncSession, email: str, exclude_ticket_id: int, limit: int = 3) -> list[str]:
    rows = await session.execute(
        select(Ticket)
        .where(Ticket.customer_email == email, Ticket.id != exclude_ticket_id, Ticket.summary.is_not(None))
        .order_by(Ticket.created_at.desc())
        .limit(limit)
    )
    return [
        f"#{t.id} ({t.created_at:%Y-%m-%d}, {t.category}, {t.status}): {t.summary}" for t in rows.scalars().all()
    ]


def to_claude_messages(turns: list[dict]) -> list[dict]:
    """Map stored turns to Claude roles; customer -> user, ai/agent -> assistant, system notes dropped."""
    out: list[dict] = []
    for t in turns:
        if t["role"] == MessageRole.CUSTOMER:
            role = "user"
        elif t["role"] in (MessageRole.AI, MessageRole.AGENT):
            role = "assistant"
        else:
            continue
        content = t["content"] if t["role"] != MessageRole.AGENT else f"[Human agent] {t['content']}"
        if out and out[-1]["role"] == role:
            out[-1]["content"] += f"\n\n{content}"
        else:
            out.append({"role": role, "content": content})
    # The conversation must start with a user turn.
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out
