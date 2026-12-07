"""Application configuration and startup validation."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "RAGDi"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_version: str = "0.1.0"
    app_debug: bool = False
    app_base_url: str = "http://localhost:5173"
    api_base_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://localhost:8080"

    # Database
    database_url: str = "postgresql+asyncpg://ragdi_app:change-me-app-password@localhost:5433/ragdi"
    database_admin_url: str = "postgresql+psycopg://ragdi_admin:change-me-admin-password@localhost:5433/ragdi"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_statement_timeout_ms: int = 15000

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # Security & JWT
    jwt_secret: SecretStr = Field(default=SecretStr("dev-insecure-jwt-secret-change-before-prod-32bytes"))
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 14
    csrf_secret: SecretStr = Field(default=SecretStr("dev-insecure-csrf-secret-change-before-prod"))
    credentials_encryption_key: SecretStr = Field(
        default=SecretStr("ZmFrZS1kZXYta2V5LTMwLWJ5dGVzLWZvci1sb2NhbC10ZXN0cw==")
    )
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    # Storage
    storage_backend: Literal["s3", "local"] = "s3"
    storage_endpoint: str = "http://localhost:9000"
    storage_region: str = "us-east-1"
    storage_bucket: str = "ragdi-documents"
    storage_access_key: str = "ragdiadmin"
    storage_secret_key: SecretStr = Field(default=SecretStr("change-me-minio-secret-key"))
    storage_use_ssl: bool = False
    local_storage_path: str = "./volumes/storage"

    # LLM Providers
    llm_provider: Literal["ollama", "openai", "gemini", "deterministic"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    openai_api_key: SecretStr = Field(default=SecretStr(""))
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: SecretStr = Field(default=SecretStr(""))
    gemini_model: str = "gemini-2.0-flash"
    allow_external_llm_providers: bool = False
    llm_timeout_seconds: int = 90

    # Embeddings & Reranking
    embedding_provider: Literal["ollama", "local", "openai", "deterministic"] = "local"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimensions: int = 384
    ollama_embedding_model: str = "nomic-embed-text"
    reranker_provider: Literal["local", "lexical", "none"] = "local"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    allow_model_download: bool = True

    # Chunking & Retrieval
    chunk_strategy: Literal["fixed", "recursive", "heading_aware", "table_aware", "parent_child"] = "heading_aware"
    chunk_size: int = 512
    chunk_overlap: int = 80
    vector_top_k: int = 40
    keyword_top_k: int = 40
    fusion_top_k: int = 30
    rerank_top_k: int = 8
    max_context_tokens: int = 4096

    # Upload & Ingestion
    max_upload_size_mb: int = 50
    ingestion_task_timeout_seconds: int = 300
    ingestion_max_retries: int = 3

    # Rate Limiting
    rate_limit_login_per_minute: int = 10
    rate_limit_api_per_minute: int = 120

    # Email / SMTP
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: SecretStr = Field(default=SecretStr(""))
    smtp_from_email: str = "noreply@ragdi.local"
    smtp_use_tls: bool = False

    # Observability
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"
    otel_enabled: bool = False
    otel_exporter_otlp_endpoint: str = "http://localhost:4317"
    prometheus_enabled: bool = True

    # Demo Seeding
    enable_demo_seed: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @model_validator(mode="after")
    def validate_production_secrets(self) -> Settings:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        if self.app_env in {"staging", "production"}:
            jwt_val = self.jwt_secret.get_secret_value()
            if len(jwt_val) < 32 or "change-me" in jwt_val or "insecure" in jwt_val:
                raise ValueError("JWT_SECRET must be a strong 32+ char secret in production/staging")
            csrf_val = self.csrf_secret.get_secret_value()
            if len(csrf_val) < 24 or "change-me" in csrf_val or "insecure" in csrf_val:
                raise ValueError("CSRF_SECRET must be configured securely in production/staging")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production/staging")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings singleton."""
    return Settings()
