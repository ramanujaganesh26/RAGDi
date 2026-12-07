"""Configurable token-aware chunking engine preserving structure and source locations."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Any

import tiktoken
from langchain_text_splitters import RecursiveCharacterTextSplitter

from ragdi.ingestion.extractors.base import ExtractedDocument

_ENCODING = tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    if not text:
        return 0
    return len(_ENCODING.encode(text, disallowed_special=()))


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class GeneratedChunk:
    chunk_id: uuid.UUID
    chunk_index: int
    content: str
    content_hash: str
    token_count: int
    page_number: int | None
    section_ref: str | None
    heading_hierarchy: list[str]
    source_location_json: dict[str, Any]
    chunking_strategy_version: str
    parent_chunk_id: uuid.UUID | None = None
    is_parent_only: bool = False
    extra_meta: dict[str, Any] = field(default_factory=dict)


def _split_tokens_fixed(text: str, chunk_size: int, overlap: int) -> list[str]:
    tokens = _ENCODING.encode(text, disallowed_special=())
    if len(tokens) <= chunk_size:
        return [text]
    step = max(chunk_size - overlap, 1)
    parts: list[str] = []
    for start in range(0, len(tokens), step):
        slice_tokens = tokens[start : start + chunk_size]
        if not slice_tokens:
            break
        parts.append(_ENCODING.decode(slice_tokens))
        if start + chunk_size >= len(tokens):
            break
    return parts


def _split_recursive(text: str, chunk_size: int, overlap: int) -> list[str]:
    splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
        encoding_name="cl100k_base",
        chunk_size=chunk_size,
        chunk_overlap=overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    return [c for c in splitter.split_text(text) if c.strip()]


def chunk_extracted_document(
    extracted: ExtractedDocument,
    *,
    strategy: str = "heading_aware",
    chunk_size: int = 512,
    chunk_overlap: int = 80,
) -> list[GeneratedChunk]:
    """Chunk an ExtractedDocument according to the configured strategy."""
    if not extracted.blocks:
        return []

    strategy_version = f"{strategy}:v1:{chunk_size}:{chunk_overlap}"

    if strategy == "fixed":
        full_text = "\n\n".join(b.text for b in extracted.blocks if b.text.strip())
        first_page = next((b.page_number for b in extracted.blocks if b.page_number is not None), None)
        return [
            GeneratedChunk(
                chunk_id=uuid.uuid4(),
                chunk_index=idx,
                content=part.strip(),
                content_hash=_sha256_text(part.strip()),
                token_count=count_tokens(part.strip()),
                page_number=first_page,
                section_ref="Document",
                heading_hierarchy=[],
                source_location_json={"strategy": "fixed"},
                chunking_strategy_version=strategy_version,
            )
            for idx, part in enumerate(_split_tokens_fixed(full_text, chunk_size, chunk_overlap))
            if part.strip()
        ]

    # Group blocks into coherent sections while preserving tables & page provenance
    chunks: list[GeneratedChunk] = []
    idx_counter = 0

    def emit_chunk(
        *,
        content: str,
        page_number: int | None,
        section_ref: str | None,
        heading_hierarchy: list[str],
        source_loc: dict[str, Any],
        parent_id: uuid.UUID | None = None,
        is_parent_only: bool = False,
    ) -> uuid.UUID:
        nonlocal idx_counter
        cleaned = content.strip()
        cid = uuid.uuid4()
        chunks.append(
            GeneratedChunk(
                chunk_id=cid,
                chunk_index=idx_counter,
                content=cleaned,
                content_hash=_sha256_text(cleaned),
                token_count=count_tokens(cleaned),
                page_number=page_number,
                section_ref=section_ref,
                heading_hierarchy=list(heading_hierarchy),
                source_location_json=source_loc,
                chunking_strategy_version=strategy_version,
                parent_chunk_id=parent_id,
                is_parent_only=is_parent_only,
            )
        )
        idx_counter += 1
        return cid

    pending_texts: list[str] = []
    pending_tokens = 0
    pending_page: int | None = None
    pending_section: str | None = None
    pending_hierarchy: list[str] = []
    pending_meta: dict[str, Any] = {}

    def flush_pending() -> None:
        nonlocal pending_tokens, pending_page, pending_section, pending_hierarchy, pending_meta
        if not pending_texts:
            return
        combined = "\n\n".join(pending_texts).strip()
        prefix = " > ".join(pending_hierarchy)
        full_content = (
            f"[{prefix}]\n{combined}" if prefix and strategy in {"heading_aware", "parent_child"} else combined
        )
        toks = count_tokens(full_content)

        if strategy == "parent_child" and toks > max(chunk_size // 2, 128):
            parent_id = emit_chunk(
                content=full_content,
                page_number=pending_page,
                section_ref=pending_section,
                heading_hierarchy=pending_hierarchy,
                source_loc=dict(pending_meta),
                is_parent_only=True,
            )
            child_size = max(chunk_size // 2, 160)
            child_overlap = min(chunk_overlap, child_size // 4)
            for part in _split_recursive(combined, child_size, child_overlap):
                child_text = f"[{prefix}]\n{part}" if prefix else part
                emit_chunk(
                    content=child_text,
                    page_number=pending_page,
                    section_ref=pending_section,
                    heading_hierarchy=pending_hierarchy,
                    source_loc=dict(pending_meta),
                    parent_id=parent_id,
                    is_parent_only=False,
                )
        elif toks > chunk_size:
            for part in _split_recursive(combined, chunk_size, chunk_overlap):
                part_text = f"[{prefix}]\n{part}" if prefix and strategy == "heading_aware" else part
                emit_chunk(
                    content=part_text,
                    page_number=pending_page,
                    section_ref=pending_section,
                    heading_hierarchy=pending_hierarchy,
                    source_loc=dict(pending_meta),
                )
        else:
            emit_chunk(
                content=full_content,
                page_number=pending_page,
                section_ref=pending_section,
                heading_hierarchy=pending_hierarchy,
                source_loc=dict(pending_meta),
            )

        pending_texts.clear()
        pending_tokens = 0
        pending_page = None
        pending_section = None
        pending_hierarchy = []
        pending_meta = {}

    for block in extracted.blocks:
        text = block.text.strip()
        if not text:
            continue

        if block.block_type == "heading":
            if strategy in {"heading_aware", "parent_child", "table_aware"}:
                flush_pending()
            pending_hierarchy = list(block.heading_hierarchy or [text])
            pending_section = block.section_ref or text
            pending_page = block.page_number
            continue

        if block.block_type == "table" and strategy in {"heading_aware", "table_aware", "parent_child"}:
            flush_pending()
            prefix = " > ".join(block.heading_hierarchy)
            table_text = f"[{prefix}]\n{text}" if prefix else text
            if count_tokens(table_text) <= max(chunk_size * 2, 1024):
                emit_chunk(
                    content=table_text,
                    page_number=block.page_number,
                    section_ref=block.section_ref,
                    heading_hierarchy=block.heading_hierarchy,
                    source_loc={**block.metadata, "block_type": "table"},
                )
            else:
                for part in _split_recursive(table_text, chunk_size, chunk_overlap):
                    emit_chunk(
                        content=part,
                        page_number=block.page_number,
                        section_ref=block.section_ref,
                        heading_hierarchy=block.heading_hierarchy,
                        source_loc={**block.metadata, "block_type": "table"},
                    )
            continue

        # Paragraph / list / slide / ocr block
        if pending_texts and (
            (block.heading_hierarchy and block.heading_hierarchy != pending_hierarchy)
            or (
                block.page_number is not None
                and pending_page is not None
                and block.page_number != pending_page
                and pending_tokens >= chunk_size // 2
            )
        ):
            flush_pending()

        if not pending_texts:
            pending_page = block.page_number
            pending_section = block.section_ref
            pending_hierarchy = list(block.heading_hierarchy)
            pending_meta = dict(block.metadata)

        block_tokens = count_tokens(text)
        if pending_tokens + block_tokens > chunk_size and pending_texts:
            flush_pending()
            pending_page = block.page_number
            pending_section = block.section_ref
            pending_hierarchy = list(block.heading_hierarchy)
            pending_meta = dict(block.metadata)

        pending_texts.append(text)
        pending_tokens += block_tokens

    flush_pending()
    return chunks
