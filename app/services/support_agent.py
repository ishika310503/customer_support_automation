"""Orchestrates one AI support turn: classify -> retrieve -> reply or hand off."""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Message, MessageRole, Ticket, TicketStatus, utcnow
from app.services import rag
from app.services.classifier import classify_ticket, sla_due_at
from app.services.embeddings import Embedder
from app.services.handoff import (
    HANDOFF_HOLDING_MESSAGE,
    create_handoff,
    post_reply_handoff_reason,
    pre_reply_handoff_reason,
)
from app.services.llm import LLM, LLMError
from app.services.memory import ConversationMemory, customer_history, to_claude_messages

logger = logging.getLogger(__name__)

HUMAN_STATES = {TicketStatus.AWAITING_HUMAN, TicketStatus.HUMAN_ASSIGNED, TicketStatus.RESOLVED}

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string", "description": "The message to send to the customer"},
        "confidence": {"type": "number", "description": "0.0-1.0: how sure you are the reply is correct and complete"},
        "handoff": {"type": "boolean"},
        "handoff_reason": {"type": "string"},
        "used_article_ids": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["reply", "confidence", "handoff", "handoff_reason", "used_article_ids"],
    "additionalProperties": False,
}

REPLY_SYSTEM = """You are the customer support assistant for {company}. You reply to customers by email or chat.

Ground every factual statement about {company}'s products, policies, prices and procedures in the
<knowledge_base> articles in the latest user turn. If the articles do not cover the question, say you
are checking with the team and set handoff to true rather than guessing. Never invent order numbers,
refund amounts, dates or policy details.

You cannot take actions on accounts (refunds, cancellations, ownership changes, security resets).
When the customer needs one, explain what happens next and set handoff to true with a short reason.

Write in the customer's language, warmly and concisely, in plain text without markdown headings.
Earlier assistant turns marked [Human agent] were written by a person on the team; stay consistent with them.

Set confidence to how likely your reply fully and correctly resolves the customer's latest message.
List the ids of the articles you relied on in used_article_ids."""


class SupportAgent:
    def __init__(self, llm: LLM, embedder: Embedder, memory: ConversationMemory) -> None:
        self.llm = llm
        self.embedder = embedder
        self.memory = memory
        self.settings = get_settings()

    async def handle_customer_message(self, session: AsyncSession, ticket_id: int) -> None:
        ticket = await session.get(Ticket, ticket_id)
        if ticket is None or ticket.status in HUMAN_STATES:
            return

        latest = await session.scalar(
            select(Message)
            .where(Message.ticket_id == ticket_id, Message.role != MessageRole.SYSTEM)
            .order_by(Message.id.desc())
            .limit(1)
        )
        # Idempotency: only answer when the customer spoke last (safe under job retries).
        if latest is None or latest.role != MessageRole.CUSTOMER:
            return

        requires_human = False
        if ticket.category is None:
            c = await classify_ticket(self.llm, ticket.subject, latest.content)
            ticket.category, ticket.priority, ticket.sentiment = c.category, c.priority, c.sentiment
            ticket.language, ticket.summary = c.language, c.summary
            ticket.sla_due_at = sla_due_at(c.priority, ticket.created_at)
            requires_human = c.requires_human

        reason = pre_reply_handoff_reason(
            customer_text=latest.content, priority=ticket.priority, requires_human=requires_human
        )
        reply: dict | None = None
        chunks: list[rag.RetrievedChunk] = []
        if reason is None:
            chunks = await rag.search(
                session, self.embedder, f"{ticket.subject}\n{latest.content}",
                top_k=self.settings.rag_top_k, min_score=self.settings.rag_min_score,
            )
            reply = await self._draft_reply(session, ticket, chunks)
            reason = post_reply_handoff_reason(reply, self.settings.handoff_confidence_threshold)
            if reply is not None:
                ticket.ai_confidence = float(reply.get("confidence", 0.0))

        if reason:
            logger.info("Ticket %s handed off: %s", ticket.id, reason)
            await create_handoff(session, ticket, reason)
            content, sources = HANDOFF_HOLDING_MESSAGE, None
        else:
            content = reply["reply"]
            used = [i for i in reply.get("used_article_ids", []) if 0 <= i < len(chunks)]
            sources = [
                {"document_id": chunks[i].document_id, "title": chunks[i].title, "score": round(chunks[i].score, 3)}
                for i in used
            ]
            ticket.status = TicketStatus.AI_RESPONDED

        session.add(Message(ticket_id=ticket.id, role=MessageRole.AI, content=content, sources=sources))
        ticket.first_response_at = ticket.first_response_at or utcnow()
        await session.commit()
        await self.memory.append(ticket.id, MessageRole.AI, content)

    async def _draft_reply(
        self, session: AsyncSession, ticket: Ticket, chunks: list[rag.RetrievedChunk]
    ) -> dict | None:
        turns = await self.memory.history(session, ticket.id)
        messages = to_claude_messages(turns)
        if not messages or messages[-1]["role"] != "user":
            return None

        past = await customer_history(session, ticket.customer_email, ticket.id)
        context = (
            f"{rag.format_context(chunks)}\n\n"
            f"<ticket subject={ticket.subject!r} category={ticket.category!r} "
            f"priority={ticket.priority!r} sentiment={ticket.sentiment!r} />\n"
            f"<customer name={ticket.customer_name!r}>\n"
            + ("\n".join(past) if past else "No earlier tickets.")
            + "\n</customer>"
        )
        messages[-1]["content"] = f"{context}\n\n<customer_message>\n{messages[-1]['content']}\n</customer_message>"

        try:
            return await self.llm.json_completion(
                system=REPLY_SYSTEM.format(company=self.settings.company_name),
                messages=messages,
                schema=REPLY_SCHEMA,
                effort=self.settings.reply_effort,
            )
        except LLMError as exc:
            logger.warning("Reply generation failed for ticket %s: %s", ticket.id, exc)
            return None
