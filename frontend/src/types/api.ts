export type Role = "owner" | "admin" | "editor" | "member" | "viewer";

export type DocumentStatus =
  | "uploaded"
  | "validating"
  | "queued"
  | "extracting"
  | "chunking"
  | "embedding"
  | "indexing"
  | "ready"
  | "failed"
  | "cancelled"
  | "retrying";

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  is_email_verified: boolean;
  is_active: boolean;
  created_at: string;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  role: Role;
  retention_days: number;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_in_seconds: number;
  csrf_token: string;
  user: UserSummary;
  organizations: OrganizationSummary[];
}

export interface MemberItem {
  membership_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  joined_at: string;
}

export interface InvitationItem {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
}

export interface KnowledgeBaseItem {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  is_default: boolean;
  is_restricted: boolean;
  document_count: number;
  created_at: string;
  updated_at: string;
}

export interface CollectionItem {
  id: string;
  knowledge_base_id: string;
  parent_id: string | null;
  name: string;
  description: string | null;
  created_at: string;
}

export interface DocumentItem {
  id: string;
  organization_id: string;
  knowledge_base_id: string;
  collection_id: string | null;
  title: string;
  filename: string;
  mime_type: string;
  file_extension: string;
  file_size_bytes: number;
  content_sha256: string;
  status: DocumentStatus;
  current_version_number: number;
  tags: string[];
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DocumentVersionItem {
  id: string;
  document_id: string;
  version_number: number;
  file_size_bytes: number;
  content_sha256: string;
  status: DocumentStatus;
  is_active_index: boolean;
  page_count: number | null;
  chunk_count: number;
  parser_name: string | null;
  chunk_strategy_version: string | null;
  error_message: string | null;
  created_at: string;
}

export interface DocumentChunkItem {
  id: string;
  chunk_index: number;
  content: string;
  token_count: number;
  page_number: number | null;
  section_ref: string | null;
  heading_hierarchy: string[];
  chunking_strategy_version: string;
  is_parent_only: boolean;
}

export interface IngestionJobItem {
  id: string;
  document_id: string;
  document_version_id: string;
  status: DocumentStatus;
  attempts: number;
  max_attempts: number;
  progress_percent: number;
  started_at: string | null;
  finished_at: string | null;
  error_message: string | null;
  cancellation_requested: boolean;
  created_at: string;
}

export interface SearchHitItem {
  chunk_id: string;
  document_id: string;
  document_version_id: string;
  knowledge_base_id: string;
  document_title: string;
  file_extension: string;
  version_number: number;
  excerpt: string;
  page_number: number | null;
  section_ref: string | null;
  heading_hierarchy: string[];
  vector_score: number | null;
  keyword_score: number | null;
  rrf_score: number;
  rerank_score: number | null;
}

export interface SearchResponse {
  query: string;
  mode: string;
  total_hits: number;
  retrieval_ms: number;
  hits: SearchHitItem[];
  diagnostics: Record<string, unknown> | null;
}

export interface CitationItem {
  id: string;
  document_id: string;
  document_version_id: string;
  chunk_id: string;
  citation_index: number;
  excerpt: string;
  page_number: number | null;
  section_ref: string | null;
  rerank_score: number | null;
  is_validated: boolean;
  document_title: string | null;
  file_extension: string | null;
  version_number: number | null;
}

export interface MessageItem {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  evidence_status: string | null;
  model_identifier: string | null;
  provider_name: string | null;
  latency_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  citations: CitationItem[];
  created_at: string;
}

export interface ConversationItem {
  id: string;
  knowledge_base_id: string | null;
  title: string;
  selected_document_ids: string[];
  is_archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProviderConfigItem {
  id: string;
  provider_type: "llm" | "embedding";
  provider_name: string;
  model_name: string;
  base_url: string | null;
  has_api_key: boolean;
  is_enabled: boolean;
  is_default: boolean;
  external_processing_approved: boolean;
  updated_at: string;
}

export interface AnalyticsSummary {
  total_documents: number;
  indexed_documents: number;
  total_knowledge_bases: number;
  active_users: number;
  total_questions: number;
  ingestion_success_rate: number;
  failed_ingestion_jobs: number;
  avg_retrieval_latency_ms: number;
  avg_response_duration_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
  unanswerable_rate_percent: number;
  citation_validation_failures: number;
  feedback: { helpful: number; unhelpful: number };
  daily_usage: Array<{ date: string; questions: number; tokens: number }>;
  by_model: Array<{ provider: string; model: string; questions: number; avg_latency_ms: number }>;
}

export interface AuditLogItem {
  id: string;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  ip_address: string | null;
  status: string;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface EvalDatasetItem {
  id: string;
  name: string;
  split: string;
  description: string | null;
  question_count: number;
  provenance: string;
  created_at: string;
}

export interface EvalRunItem {
  id: string;
  dataset_id: string;
  configuration_name: string;
  status: string;
  metrics: Record<string, unknown>;
  completed_at: string | null;
  created_at: string;
}
