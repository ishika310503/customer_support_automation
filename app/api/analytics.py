from fastapi import APIRouter, Depends
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import get_redis
from app.services.analytics import get_summary

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary")
async def summary(
    refresh: bool = False,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
):
    return await get_summary(session, redis, refresh=refresh)
