"""Centralized Pydantic settings for NoteStudy."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables with safe offline defaults."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # External credentials (loaded from env; never committed)
    gemini_api_key: str | None = Field(default=None, repr=False)
    supabase_url: str | None = Field(default=None)
    supabase_publishable_key: str | None = Field(default=None, repr=False)
    supabase_secret_key: str | None = Field(default=None, repr=False)
    supabase_service_role_key: str | None = Field(default=None, repr=False)
    cohere_api_key: str | None = Field(default=None, repr=False)
    # Google OAuth client (Web) used to read the student's Gmail; both empty means the mailbox is off.
    google_client_id: str | None = Field(default=None)
    google_client_secret: str | None = Field(default=None, repr=False)
    # Optional secret passphrase used to encrypt stored Gmail refresh tokens at rest.
    mail_token_encryption_key: str | None = Field(default=None, repr=False)

    # Models & vector dimensions
    gemini_chat_model: str = Field(default="gemini-3.8-flash")
    gemini_embedding_model: str = Field(default="gemini-embedding-001")
    embedding_dimensions: int = Field(default=1536, ge=64, le=3072)
    cohere_rerank_model: str = Field(default="rerank-v3.5")
    cohere_base_url: str = Field(default="https://api.cohere.com")
    # Hugging Face cross-encoder run on this machine (needs torch + sentence-transformers); empty means off.
    local_rerank_model: str | None = Field(default=None)
    gemini_base_url: str = Field(default="https://generativelanguage.googleapis.com/v1beta")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434")
    ollama_chat_model: str = Field(default="qwen3:4b", min_length=1)
    # Router and rewrite model; empty means OLLAMA_CHAT_MODEL.
    ollama_router_model: str | None = Field(default=None)
    ollama_num_ctx: int = Field(default=8192, ge=2048, le=131072)
    ollama_timeout_seconds: float = Field(default=240.0, ge=1.0, le=600.0)

    # PDF chunking & Vietnamese tokenizer tunables
    pdf_bridge: bool = Field(default=False)
    hybrid_strategy: Literal["rrf", "weighted"] = "rrf"
    hybrid_vector_weight: float = Field(default=0.65, ge=0, le=1)
    dynamic_context: bool = True
    gemini_context_budget: int = Field(default=32768, ge=2048)
    model_prompt_hints: bool = False
    detect_ollama: bool = False

    chunk_size: int = Field(default=800, ge=100, le=8000)
    chunk_overlap: int = Field(default=120, ge=0, le=2000)
    tokenizer_fold_accents: bool = Field(default=False)
    tokenizer_include_bigrams: bool = Field(default=False)

    # Retrieval, fusion & reranking tunables
    vector_top_k: int = Field(default=20, ge=1, le=100)
    keyword_top_k: int = Field(default=20, ge=1, le=100)
    rrf_k: int = Field(default=60, ge=1, le=1000)
    rrf_max_results: int = Field(default=20, ge=1, le=20)
    rerank_top_n: int = Field(default=8, ge=1, le=20)
    rerank_score_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    bm25_k1: float = Field(default=1.5, ge=0.1, le=5.0)
    bm25_b: float = Field(default=0.75, ge=0.0, le=1.0)
    bm25_page_size: int = Field(default=500, ge=50, le=2000)

    # Resiliency & batching
    http_timeout_seconds: float = Field(default=25.0, ge=1.0, le=120.0)
    max_retries: int = Field(default=3, ge=0, le=8)
    retry_base_delay_seconds: float = Field(default=0.5, ge=0.05, le=10.0)
    retry_max_delay_seconds: float = Field(default=8.0, ge=0.1, le=60.0)
    embedding_batch_size: int = Field(default=32, ge=1, le=256)
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)
    max_history_turns: int = Field(default=10, ge=0, le=40)

    # Localhost server assumption (single-user local tool)
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = Field(default="INFO")
    trust_proxy_headers: bool = Field(default=False)
    enable_docs: bool = Field(default=True)

    @field_validator("rerank_score_threshold", mode="before")
    @classmethod
    def _empty_threshold_to_none(cls, value: object) -> object:
        if value is None or value == "":
            return None
        return value

    @field_validator("supabase_url", "gemini_base_url", "cohere_base_url", "ollama_base_url", mode="before")
    @classmethod
    def _strip_trailing_slash(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip().rstrip("/")
            return cleaned or None
        return value

    @field_validator("gemini_chat_model", "gemini_embedding_model", mode="before")
    @classmethod
    def _normalize_model_name(cls, value: str) -> str:
        if isinstance(value, str):
            model = value.strip().removeprefix("models/")
            if not model or not all(char.isascii() and (char.isalnum() or char in "-._") for char in model):
                raise ValueError("Gemini model must be a valid model ID")
            return model
        return value

    @model_validator(mode="after")
    def _validate_chunk_overlap(self) -> Settings:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be strictly smaller than chunk_size")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()
