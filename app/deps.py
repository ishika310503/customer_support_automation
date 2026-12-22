from arq.connections import ArqRedis
from fastapi import Request
from redis.asyncio import Redis

from app.services.embeddings import Embedder
from app.services.memory import ConversationMemory


def get_redis(request: Request) -> Redis:
    return request.app.state.redis


def get_queue(request: Request) -> ArqRedis:
    return request.app.state.queue


def get_memory(request: Request) -> ConversationMemory:
    return ConversationMemory(request.app.state.redis)


def get_embedder(request: Request) -> Embedder:
    return request.app.state.embedder
