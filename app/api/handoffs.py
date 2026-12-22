from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Handoff, HandoffStatus
from app.schemas import ClaimRequest, HandoffOut
from app.services.handoff import claim_handoff

router = APIRouter(prefix="/api/handoffs", tags=["handoffs"])


@router.get("", response_model=list[HandoffOut])
async def list_handoffs(status_: str = Query(HandoffStatus.PENDING, alias="status"), session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(Handoff).where(Handoff.status == status_).order_by(Handoff.created_at))
    return rows.scalars().all()


@router.post("/{handoff_id}/claim", response_model=HandoffOut)
async def claim(handoff_id: int, payload: ClaimRequest, session: AsyncSession = Depends(get_session)):
    handoff = await session.get(Handoff, handoff_id, with_for_update=True)
    if handoff is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Handoff not found")
    if handoff.status != HandoffStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Handoff already {handoff.status}")
    await claim_handoff(session, handoff, payload.agent)
    await session.commit()
    return handoff
