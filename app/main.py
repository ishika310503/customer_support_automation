from contextlib import asynccontextmanager
from pathlib import Path

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis

from app.api import analytics, handoffs, knowledge, tickets
from app.config import get_settings
from app.db import init_db
from app.services.embeddings import build_embedder

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    await init_db()
    app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
    app.state.queue = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    app.state.embedder = build_embedder()
    yield
    await app.state.queue.aclose()
    await app.state.redis.aclose()


app = FastAPI(title=get_settings().app_name, version="0.1.0", lifespan=lifespan)
app.include_router(tickets.router)
app.include_router(handoffs.router)
app.include_router(knowledge.router)
app.include_router(analytics.router)


@app.get("/health", tags=["meta"])
async def health():
    await app.state.redis.ping()
    return {"status": "ok"}


app.mount("/static", StaticFiles(directory=STATIC), name="static")

PAGES = {"/": "dashboard", "/dashboard": "dashboard", "/inbox": "inbox", "/chat": "chat", "/knowledge": "knowledge"}


def _page_route(name: str):
    async def page():
        return FileResponse(STATIC / f"{name}.html")

    return page


for path, name in PAGES.items():
    app.add_api_route(path, _page_route(name), include_in_schema=False)
