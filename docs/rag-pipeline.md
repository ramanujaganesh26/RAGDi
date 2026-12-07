# RAGDi RAG Pipeline Documentation

## Ingestion Pipeline
1. **Upload & Validation**: Verify extension, max size, magic-byte MIME type, compute SHA-256 hash for duplicate detection, store raw bytes in private S3/MinIO bucket under `orgs/{org_id}/docs/{doc_id}/v{version}/{uuid}.{ext}`.
2. **Extraction (`ragdi.ingestion.extractors`)**:
   - PDF / Scanned PDF / DOCX / PPTX / HTML: Docling primary extractor with structured block extraction (headings, paragraphs, tables, page numbers, bounding boxes where available) + `pypdf` / `python-docx` / `python-pptx` / `BeautifulSoup` fallbacks and optional RapidOCR/Tesseract for scanned images.
   - XLSX / CSV: `openpyxl` / `csv` preserving sheet names and cell ranges (`Sheet1!A1:D12`).
   - Markdown / TXT: Heading/section parser preserving line/section anchors.
3. **Chunking (`ragdi.ingestion.chunking`)**:
   - Strategies: `fixed`, `recursive`, `heading_aware` (default, 512 tokens / 80 overlap), `table_aware`, `parent_child`, `semantic`.
   - Never fabricates page numbers or bounding boxes when source format lacks pagination.
4. **Embedding & Indexing**:
   - Batched L2-normalized embeddings (`BAAI/bge-small-en-v1.5`, 384-d default), cached by `(content_hash, model_id)`.
   - Atomic version cutover: mark new version `ready` and prior version embeddings inactive inside a single DB transaction.

## Query Execution Pipeline
```text
User Question -> Auth & Tenant RBAC -> Conversation History -> Query Normalization
-> Optional Rewriting / Multi-Query / Multi-Hop Decomposition
-> Permission-Filtered Retrieval:
     [Dense Vector Top-40 (pgvector cosine)] + [Keyword Top-40 (PostgreSQL tsvector)]
-> Reciprocal Rank Fusion (k=60 -> Top-30)
-> Cross-Encoder Reranking (Top-8)
-> Evidence Deduplication & Parent-Child Context Expansion
-> Context Window Token Budgeting (Untrusted Data Framing)
-> Streaming LLM Generation (provisional SSE tokens)
-> Deterministic Citation Validator + Abstention Check -> Final Validated Payload
```
