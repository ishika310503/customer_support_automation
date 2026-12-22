from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class TicketCreate(BaseModel):
    customer_email: EmailStr
    customer_name: str | None = None
    subject: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1)
    channel: str = "web"


class CustomerMessageCreate(BaseModel):
    content: str = Field(min_length=1)


class AgentReplyCreate(BaseModel):
    agent: str
    content: str = Field(min_length=1)


class HandoffRequest(BaseModel):
    reason: str = "Manual escalation"


class ClaimRequest(BaseModel):
    agent: str


class ResolveRequest(BaseModel):
    resolved_by: str = Field(default="human", pattern="^(ai|human|customer)$")


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    author: str | None
    sources: list | None
    created_at: datetime


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_email: str
    customer_name: str | None
    subject: str
    channel: str
    status: str
    category: str | None
    priority: str
    sentiment: str | None
    language: str | None
    summary: str | None
    ai_confidence: float | None
    assigned_agent: str | None
    resolved_by: str | None
    sla_due_at: datetime | None
    sla_breached: bool
    first_response_at: datetime | None
    resolved_at: datetime | None
    created_at: datetime


class TicketDetail(TicketOut):
    messages: list[MessageOut] = []


class HandoffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    reason: str
    status: str
    agent: str | None
    created_at: datetime
    claimed_at: datetime | None


class KBDocumentCreate(BaseModel):
    title: str
    content: str = Field(min_length=1)
    source: str | None = None


class KBDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    source: str | None
    indexed: bool
    created_at: datetime


class KBSearchResult(BaseModel):
    chunk_id: int
    document_id: int
    title: str
    content: str
    score: float
