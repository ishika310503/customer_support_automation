from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "AI Customer Support Automation Platform"
    company_name: str = "Acme"

    database_url: str = "postgresql+asyncpg://support:support@localhost:5432/support"
    redis_url: str = "redis://localhost:6379/0"

    # LLM
    llm_provider: str = "claude"  # "claude" | "gemini"
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    anthropic_model: str = "claude-opus-5-5"
    classification_effort: str = "low"
    reply_effort: str = "medium"
    enable_refusal_fallback: bool = True

    # Embeddings / RAG
    embedding_provider: str = "hashing"  # "hashing" | "voyage" | "gemini"
    voyage_model: str = "voyage-3.5"
    embedding_dim: int = 1024
    rag_top_k: int = 4
    rag_min_score: float = 0.05

    # Conversation memory
    memory_window: int = 20
    memory_ttl_seconds: int = 7 * 24 * 3600

    # Handoff / lifecycle
    handoff_confidence_threshold: float = 0.6
    auto_resolve_after_hours: int = 48

    analytics_cache_seconds: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
