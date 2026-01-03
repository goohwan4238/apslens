"""Application configuration using pydantic-settings."""

from functools import lru_cache
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: str = Field(default="development")
    app_debug: bool = Field(default=True)
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8080)

    # Database - System DB (APSLens metadata: prompts, query_history, etc.)
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/apslens"
    )
    database_sync_url: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/apslens"
    )

    # Target Database - Analysis target DB (for schema extraction and query execution)
    target_database_url: str = Field(
        default=""  # If empty, use database_url
    )
    target_database_sync_url: str = Field(
        default=""  # If empty, use database_sync_url
    )

    @property
    def effective_target_db_url(self) -> str:
        """Get effective target database URL (fallback to system DB if not set)."""
        return self.target_database_url or self.database_url

    @property
    def effective_target_db_sync_url(self) -> str:
        """Get effective target database sync URL (fallback to system DB if not set)."""
        return self.target_database_sync_url or self.database_sync_url

    # ChromaDB
    chroma_host: str = Field(default="localhost")
    chroma_port: int = Field(default=8000)
    chroma_persist_directory: str = Field(default="./chroma_data")

    # OpenAI
    openai_api_key: str = Field(default="")

    # LLM Settings
    llm_model: str = Field(default="gpt-4o")
    llm_temperature: float = Field(default=0.0)
    embedding_model: str = Field(default="text-embedding-3-small")

    # Query Settings
    query_timeout_seconds: int = Field(default=30)
    query_max_rows: int = Field(default=1000)
    max_retries: int = Field(default=3)

    # Intent Stack Settings (NEW_QUERY 판단용)
    similarity_threshold: float = Field(
        default=0.5,
        description="NEW_QUERY 판단 유사도 임계값 (이하이면 새 질문 후보)"
    )
    similarity_threshold_hard: float = Field(
        default=0.3,
        description="강제 NEW_QUERY 임계값 (이하이면 무조건 새 질문)"
    )

    # CORS
    cors_origins: List[str] = Field(
        default=["http://localhost:5173", "http://localhost:3000"]
    )

    # LangSmith Monitoring
    langsmith_api_key: Optional[str] = Field(
        default=None,
        description="LangSmith API key for tracing"
    )
    langsmith_project: str = Field(
        default="apslens-deep-agent",
        description="LangSmith project name"
    )
    langsmith_enable_tracing: bool = Field(
        default=False,
        description="Enable LangSmith tracing"
    )
    langsmith_endpoint: Optional[str] = Field(
        default=None,
        description="LangSmith endpoint URL (for self-hosted)"
    )

    @property
    def chroma_url(self) -> str:
        """Get ChromaDB connection URL."""
        return f"http://{self.chroma_host}:{self.chroma_port}"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
