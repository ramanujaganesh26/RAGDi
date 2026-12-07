"""Pydantic schemas for knowledge bases, documents, search, chat, providers, analytics, and evaluations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ragdi.models.auth import RoleEnum
from ragdi.models.knowledge import DocumentStatusEnum


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    is_restricted: bool = False


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    is_restricted: bool | None = None


class KnowledgeBaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str | None
    is_default: bool
    is_restricted: bool
    document_count: int = 0
    created_at: datetime
    updated_at: datetime


class KBPermissionUpsert(BaseModel):
    user_id: uuid.UUID
    role: RoleEnum


class KBPermissionResponse(BaseModel):
    id: uuid.UUID
    knowledge_base_id: uuid.UUID
    user_id: uuid.UUID
    user_email: str
    user_name: str
    role: RoleEnum


class CollectionCreate(BaseModel):
    knowledge_base_id: uuid.UUID
    parent_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)


class CollectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    knowledge_base_id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    description: str | None
    created_at: datetime


class DocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    tags: list[str] | None = None
    collection_id: uuid.UUID | None = None


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    collection_id: uuid.UUID | None
    title: str
    filename: str
    mime_type: str
    file_extension: str
    file_size_bytes: int
    content_sha256: str
    status: DocumentStatusEnum
    current_version_number: int
    tags: list[str]
    metadata_json: dict[str, object]
    created_at: datetime
    updated_at: datetime


class DocumentVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    version_number: int
    file_size_bytes: int
    content_sha256: str
    status: DocumentStatusEnum
    is_active_index: bool
    page_count: int | None
    chunk_count: int
    parser_name: str | None
    chunk_strategy_version: str | None
    error_message: str | None
    created_at: datetime


class DocumentChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chunk_index: int
    content: str
    token_count: int
    page_number: int | None
    section_ref: str | None
    heading_hierarchy: list[str]
    chunking_strategy_version: str
    is_parent_only: bool


class IngestionJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    status: DocumentStatusEnum
    attempts: int
    max_attempts: int
    progress_percent: int
    started_at: datetime | None
    finished_at: datetime | None
    error_message: str | None
    cancellation_requested: bool
    created_at: datetime


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    mode: Literal["hybrid", "vector", "keyword"] = "hybrid"
    knowledge_base_ids: list[uuid.UUID] | None = None
    document_ids: list[uuid.UUID] | None = None
    file_types: list[str] | None = None
    tags: list[str] | None = None
    version_numbers: list[int] | None = None
    limit: int = Field(default=15, ge=1, le=50)
    include_diagnostics: bool = False


class SearchHitResponse(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    document_title: str
    file_extension: str
    version_number: int
    excerpt: str
    page_number: int | None
    section_ref: str | None
    heading_hierarchy: list[str]
    vector_score: float | None
    keyword_score: float | None
    rrf_score: float
    rerank_score: float | None


class SearchResponse(BaseModel):
    query: str
    mode: str
    total_hits: int
    retrieval_ms: int
    hits: list[SearchHitResponse]
    diagnostics: dict[str, object] | None = None


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=240)
    knowledge_base_id: uuid.UUID | None = None
    selected_document_ids: list[uuid.UUID] = Field(default_factory=list)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    knowledge_base_id: uuid.UUID | None = None
    selected_document_ids: list[uuid.UUID] | None = None
    is_archived: bool | None = None


class CitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    chunk_id: uuid.UUID
    citation_index: int
    excerpt: str
    page_number: int | None
    section_ref: str | None
    rerank_score: float | None
    is_validated: bool
    document_title: str | None = None
    file_extension: str | None = None
    version_number: int | None = None


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    evidence_status: str | None
    model_identifier: str | None
    provider_name: str | None
    latency_ms: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    citations: list[CitationResponse] = Field(default_factory=list)
    created_at: datetime


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    title: str
    selected_document_ids: list[str]
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class ChatQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    knowledge_base_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = None
    retrieval_mode: Literal["hybrid", "vector", "keyword"] = "hybrid"
    provider_name: str | None = None
    model_name: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class FeedbackCreate(BaseModel):
    message_id: uuid.UUID
    rating: Literal["helpful", "unhelpful"]
    comment: str | None = Field(default=None, max_length=1000)


class ProviderConfigUpsert(BaseModel):
    provider_type: Literal["llm", "embedding"] = "llm"
    provider_name: Literal["ollama", "openai", "gemini", "deterministic"]
    model_name: str = Field(min_length=1, max_length=128)
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    is_enabled: bool = True
    is_default: bool = False
    external_processing_approved: bool = False


class ProviderConfigResponse(BaseModel):
    id: uuid.UUID
    provider_type: str
    provider_name: str
    model_name: str
    base_url: str | None
    has_api_key: bool
    is_enabled: bool
    is_default: bool
    external_processing_approved: bool
    updated_at: datetime


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    ip_address: str | None
    status: str
    details_json: dict[str, object]
    created_at: datetime


class EvaluationRunRequest(BaseModel):
    dataset_id: uuid.UUID
    configuration_name: str = Field(default="hybrid_rerank", max_length=128)
    retrieval_mode: Literal["vector", "keyword", "hybrid"] = "hybrid"
    use_reranker: bool = True
    enable_adaptive: bool = True
