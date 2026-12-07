"""Deterministic citation validation against retrieved evidence chunks."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ragdi.rag.providers.llm import ABSTENTION_TEXT
from ragdi.rag.retrieval.retriever import RetrievedCandidate

_CITATION_MARKER_RE = re.compile(r"\[(\d+)\]")
_WORD_RE = re.compile(r"[a-z0-9]{3,}")


@dataclass
class ValidatedCitation:
    citation_index: int
    candidate: RetrievedCandidate
    excerpt: str
    is_validated: bool


@dataclass
class CitationValidationReport:
    is_valid: bool
    evidence_status: str  # grounded | partial | insufficient | failed_validation
    citations: list[ValidatedCitation]
    invalid_indices: list[int]
    ungrounded_warnings: list[str]


def validate_answer_citations(
    *,
    answer_text: str,
    candidates: list[RetrievedCandidate],
) -> CitationValidationReport:
    """Verify every [N] citation marker in answer_text maps to an actual retrieved chunk."""
    cleaned = answer_text.strip()
    if ABSTENTION_TEXT.lower() in cleaned.lower():
        return CitationValidationReport(
            is_valid=True,
            evidence_status="insufficient",
            citations=[],
            invalid_indices=[],
            ungrounded_warnings=[],
        )

    referenced_indices: list[int] = []
    for match in _CITATION_MARKER_RE.finditer(cleaned):
        idx = int(match.group(1))
        if idx not in referenced_indices:
            referenced_indices.append(idx)

    if not candidates:
        if referenced_indices:
            return CitationValidationReport(
                is_valid=False,
                evidence_status="failed_validation",
                citations=[],
                invalid_indices=referenced_indices,
                ungrounded_warnings=["Citations emitted despite empty retrieved evidence."],
            )
        return CitationValidationReport(
            is_valid=True,
            evidence_status="insufficient",
            citations=[],
            invalid_indices=[],
            ungrounded_warnings=[],
        )

    invalid_indices = [idx for idx in referenced_indices if idx < 1 or idx > len(candidates)]
    validated: list[ValidatedCitation] = []
    warnings: list[str] = []

    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    for idx in referenced_indices:
        if idx < 1 or idx > len(candidates):
            warnings.append(f"Fabricated or out-of-range citation [{idx}].")
            continue
        cand = candidates[idx - 1]
        cand_words = set(_WORD_RE.findall(cand.content.lower()))
        citing_sents = [s for s in sentences if f"[{idx}]" in s]
        supported = True
        if citing_sents and cand_words:
            sent_words = set(_WORD_RE.findall(" ".join(citing_sents).lower()))
            overlap = len(sent_words & cand_words)
            if len(sent_words) >= 4 and overlap == 0:
                supported = False
                warnings.append(f"Citation [{idx}] lacks lexical support in chunk {cand.chunk_id}.")

        excerpt = cand.content[:420].strip()
        validated.append(
            ValidatedCitation(
                citation_index=idx,
                candidate=cand,
                excerpt=excerpt,
                is_validated=supported,
            )
        )

    if invalid_indices:
        return CitationValidationReport(
            is_valid=False,
            evidence_status="failed_validation",
            citations=validated,
            invalid_indices=invalid_indices,
            ungrounded_warnings=warnings,
        )

    if not validated and cleaned:
        warnings.append("Answer contains factual text without inline source citations.")
        return CitationValidationReport(
            is_valid=False,
            evidence_status="partial",
            citations=[],
            invalid_indices=[],
            ungrounded_warnings=warnings,
        )

    all_supported = all(c.is_validated for c in validated)
    has_missing_marker = any(
        phrase in cleaned.lower()
        for phrase in ("not specified", "does not mention", "insufficient", "unknown", "missing")
    )
    status = "partial" if (has_missing_marker or not all_supported) else "grounded"
    return CitationValidationReport(
        is_valid=all_supported,
        evidence_status=status,
        citations=validated,
        invalid_indices=[],
        ungrounded_warnings=warnings,
    )
