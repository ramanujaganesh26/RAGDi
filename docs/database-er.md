# Database Entity-Relationship Diagram

```mermaid
erDiagram
    organizations ||--o{ memberships : has
    users ||--o{ memberships : belongs_to
    users ||--o{ sessions : owns
    organizations ||--o{ invitations : issues
    organizations ||--o{ knowledge_bases : owns
    knowledge_bases ||--o{ knowledge_base_permissions : restricts
    knowledge_bases ||--o{ collections : organizes
    knowledge_bases ||--o{ documents : contains
    documents ||--o{ document_versions : versions
    document_versions ||--o{ ingestion_jobs : processes
    document_versions ||--o{ document_chunks : splits_into
    document_chunks ||--o{ chunk_embeddings : embeds
    organizations ||--o{ conversations : owns
    knowledge_bases ||--o{ conversations : scopes
    conversations ||--o{ messages : contains
    messages ||--o{ citations : grounds
    document_chunks ||--o{ citations : referenced_by
    messages ||--o{ feedback : receives
    organizations ||--o{ provider_configs : configures
    organizations ||--o{ usage_records : meters
    organizations ||--o{ audit_logs : records
    organizations ||--o{ evaluation_datasets : evaluates
    evaluation_datasets ||--o{ evaluation_runs : executes
```

## Tenant Isolation Guarantees
- Every tenant-scoped table carries `organization_id UUID NOT NULL` indexed for B-tree scans.
- PostgreSQL Row-Level Security (`ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY`) is enforced on tenant tables for role `ragdi_app` (`NOBYPASSRLS`) via `current_setting('app.current_org_id', true)::uuid`.
- Application transactions invoke `set_tenant_context(session, org_id)` immediately after opening a transaction.
