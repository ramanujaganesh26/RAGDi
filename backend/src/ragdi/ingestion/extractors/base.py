"""Normalized extracted document representation shared across all format parsers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ExtractedBlock:
    """A single structural element extracted from a source document."""

    text: str
    block_type: str  # title | heading | paragraph | list | table | ocr | slide | sheet
    page_number: int | None = None
    section_ref: str | None = None
    heading_hierarchy: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractedDocument:
    """Structured extraction output returned by a format parser."""

    parser_name: str
    blocks: list[ExtractedBlock]
    page_count: int | None = None
    extracted_metadata: dict[str, Any] = field(default_factory=dict)
