from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_session
from app.deps import get_memory, get_queue
from app.models import Message, MessageRole, Ticket, TicketStatus, utcnow
from app.schemas import (
    AgentReplyCreate,
    CustomerMessageCreate,
    HandoffOut,
    HandoffRequest,
    ResolveRequest,
    TicketCreate,
    TicketDetail,
    TicketOut,
)
from app.services.handoff import complete_open_handoffs, create_handoff
from app.services.memory import ConversationMemory

router = APIRouter(prefix="/api/tickets", tags=["tickets"])

AI_HANDLES = {TicketStatus.OPEN, TicketStatus.AI_RESPONDED}


async def _load(session: AsyncSession, ticket_id: int) -> Ticket:
    ticket = await session.scalar(
        select(Ticket).where(Ticket.id == ticket_id).options(selectinload(Ticket.messages))
    )
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    return ticket


@router.post("", response_model=TicketDetail, status_code=status.HTTP_202_ACCEPTED)
async def create_ticket(
    payload: TicketCreate,
    session: AsyncSession = Depends(get_session),
    queue: ArqRedis = Depends(get_queue),
    memory: ConversationMemory = Depends(get_memory),
):
    ticket = Ticket(
        customer_email=payload.customer_email,
        customer_name=payload.customer_name,
        subject=payload.subject,
        channel=payload.channel,
        last_customer_message_at=utcnow(),
    )
    session.add(ticket)
    await session.flush()
    session.add(Message(ticket_id=ticket.id, role=MessageRole.CUSTOMER, content=payload.body))
    await session.commit()
    await memory.append(ticket.id, MessageRole.CUSTOMER, payload.body)
    await queue.enqueue_job("process_ticket", ticket.id)
    return await _load(session, ticket.id)


@router.get("", response_model=list[TicketOut])
async def list_tickets(
    status_: str | None = Query(None, alias="status"),
    priority: str | None = None,
    category: str | None = None,
    customer_email: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
):
    q = select(Ticket).order_by(Ticket.created_at.desc()).limit(limit).offset(offset)
    if status_:
        q = q.where(Ticket.status == status_)
    if priority:
        q = q.where(Ticket.priority == priority)
    if category:
        q = q.where(Ticket.category == category)
    if customer_email:
        q = q.where(Ticket.customer_email == customer_email)
    return (await session.execute(q)).scalars().all()


@router.get("/{ticket_id}", response_model=TicketDetail)
async def get_ticket(ticket_id: int, session: AsyncSession = Depends(get_session)):
    return await _load(session, ticket_id)


@router.post("/{ticket_id}/messages", response_model=TicketDetail, status_code=status.HTTP_202_ACCEPTED)
async def add_customer_message(
    ticket_id: int,
    payload: CustomerMessageCreate,
    session: AsyncSession = Depends(get_session),
    queue: ArqRedis = Depends(get_queue),
    memory: ConversationMemory = Depends(get_memory),
):
    ticket = await _load(session, ticket_id)
    if ticket.status == TicketStatus.RESOLVED:  # a reply re-opens the ticket
        ticket.status, ticket.resolved_at, ticket.resolved_by = TicketStatus.OPEN, None, None
    ticket.last_customer_message_at = utcnow()
    session.add(Message(ticket_id=ticket.id, role=MessageRole.CUSTOMER, content=payload.content))
    await session.commit()
    await memory.append(ticket.id, MessageRole.CUSTOMER, payload.content)
    if ticket.status in AI_HANDLES:  # otherwise a human owns the conversation
        await queue.enqueue_job("process_ticket", ticket.id)
    session.expire_all()
    return await _load(session, ticket.id)


@router.post("/{ticket_id}/agent-reply", response_model=TicketDetail)
async def agent_reply(
    ticket_id: int,
    payload: AgentReplyCreate,
    session: AsyncSession = Depends(get_session),
    memory: ConversationMemory = Depends(get_memory),
):
    ticket = await _load(session, ticket_id)
    if ticket.status != TicketStatus.HUMAN_ASSIGNED:
        ticket.status = TicketStatus.HUMAN_ASSIGNED
        ticket.assigned_agent = payload.agent
    session.add(Message(ticket_id=ticket.id, role=MessageRole.AGENT, content=payload.content, author=payload.agent))
    ticket.first_response_at = ticket.first_response_at or utcnow()
    await session.commit()
    await memory.append(ticket.id, MessageRole.AGENT, payload.content)
    session.expire_all()
    return await _load(session, ticket.id)


@router.post("/{ticket_id}/handoff", response_model=HandoffOut)
async def request_handoff(ticket_id: int, payload: HandoffRequest, session: AsyncSession = Depends(get_session)):
    ticket = await _load(session, ticket_id)
    handoff = await create_handoff(session, ticket, payload.reason)
    await session.commit()
    return handoff


@router.post("/{ticket_id}/resolve", response_model=TicketOut)
async def resolve_ticket(ticket_id: int, payload: ResolveRequest, session: AsyncSession = Depends(get_session)):
    ticket = await _load(session, ticket_id)
    ticket.status = TicketStatus.RESOLVED
    ticket.resolved_by = payload.resolved_by
    ticket.resolved_at = utcnow()
    await complete_open_handoffs(session, ticket.id)
    await session.commit()
    return ticket
