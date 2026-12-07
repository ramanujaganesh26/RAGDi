"""Tests for upload validation, object store path safety, multi-format parsing, and chunking."""
from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path

import docx
import openpyxl
import pytest
from PIL import Image
from pptx import Presentation

from ragdi.core.exceptions import ValidationError
from ragdi.ingestion.chunking.engine import chunk_extracted_document, count_tokens
from ragdi.ingestion.extractors.parsers import extract_document_bytes
from ragdi.ingestion.validation import sanitize_filename, validate_upload_bytes
from ragdi.storage.object_store import LocalObjectStore, build_storage_key


def test_filename_sanitization_and_storage_key() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("..\\..\\secret\\report 2026.pdf") == "report 2026.pdf"
    key = build_storage_key(
        organization_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        version_number=2,
        extension="pdf;rm -rf",
    )
    assert key.endswith(".pdfrmrf")


def test_local_object_store_blocks_path_traversal(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    store.put_bytes("orgs/a/file.txt", b"hello", "text/plain")
    assert store.get_bytes("orgs/a/file.txt") == b"hello"
    with pytest.raises(ValidationError):
        store.get_bytes("../../outside.txt")


def test_upload_validation_blocks_spoofed_magic_bytes_and_zip_bombs() -> None:
    with pytest.raises(ValidationError, match="Invalid PDF"):
        validate_upload_bytes(filename="fake.pdf", content_type="application/pdf", data=b"not-a-pdf")

    with pytest.raises(ValidationError, match="Unsupported"):
        validate_upload_bytes(filename="payload.exe", content_type="application/octet-stream", data=b"MZ123")

    # Excessive archive entries (> 2000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(2005):
            zf.writestr(f"f{i}.xml", "x")
    with pytest.raises(ValidationError, match="maximum permitted entry count"):
        validate_upload_bytes(filename="bomb.docx", content_type=None, data=buf.getvalue())


def test_extract_docx_pptx_xlsx_csv_md_html_and_image() -> None:
    # DOCX
    d = docx.Document()
    d.add_heading("Leave Policy", level=1)
    d.add_paragraph("Employees accrue 22 days of paid leave.")
    tbl = d.add_table(rows=2, cols=2)
    tbl.rows[0].cells[0].text = "Type"
    tbl.rows[0].cells[1].text = "Days"
    tbl.rows[1].cells[0].text = "Annual"
    tbl.rows[1].cells[1].text = "22"
    dbuf = io.BytesIO()
    d.save(dbuf)
    docx_res = extract_document_bytes(data=dbuf.getvalue(), extension="docx", filename="leave.docx")
    assert any("22 days" in b.text for b in docx_res.blocks)
    assert any(b.block_type == "table" for b in docx_res.blocks)

    # PPTX
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Q4 Sales"
    slide.placeholders[1].text = "ARR reached $58.2M."
    pbuf = io.BytesIO()
    prs.save(pbuf)
    pptx_res = extract_document_bytes(data=pbuf.getvalue(), extension="pptx", filename="sales.pptx")
    assert pptx_res.page_count == 1
    assert any("Slide 1" in (b.section_ref or "") for b in pptx_res.blocks)

    # XLSX
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["Dept", "Spend"])
    ws.append(["Engineering", 16650000])
    xbuf = io.BytesIO()
    wb.save(xbuf)
    xlsx_res = extract_document_bytes(data=xbuf.getvalue(), extension="xlsx", filename="budget.xlsx")
    assert xlsx_res.blocks[0].section_ref == "Budget!A1:B2"

    # CSV
    csv_res = extract_document_bytes(data=b"Region,ARR\nNA,38.4M\n", extension="csv", filename="sales.csv")
    assert "38.4M" in csv_res.blocks[0].text

    # Markdown
    md_res = extract_document_bytes(
        data=b"# Security\n\n## MFA\n\nMFA is mandatory for all staff.\n",
        extension="md",
        filename="sec.md",
    )
    assert any(b.heading_hierarchy == ["Security", "MFA"] for b in md_res.blocks)

    # HTML (script stripped)
    html_res = extract_document_bytes(
        data=b"<html><script>alert(1)</script><h1>Specs</h1><p>IP67 aluminum</p></html>",
        extension="html",
        filename="spec.html",
    )
    combined = " ".join(b.text for b in html_res.blocks)
    assert "alert(1)" not in combined
    assert "IP67" in combined

    # PNG (ensures no text fabrication when OCR unavailable)
    img = Image.new("RGB", (60, 20), color=(255, 255, 255))
    ibuf = io.BytesIO()
    img.save(ibuf, format="PNG")
    img_res = extract_document_bytes(data=ibuf.getvalue(), extension="png", filename="scan.png")
    assert img_res.parser_name.startswith("image-") or img_res.parser_name == "rapidocr"


def test_chunking_strategies_preserve_structure_and_parents() -> None:
    md_bytes = (
        b"# Handbook\n\n## Annual Leave\n\n"
        + ("Employees accrue 22 annual leave days per year with 5 days carryover. " * 25).encode("utf-8")
        + b"\n\n| Tier | SLA |\n|---|---|\n| Enterprise | 30m |\n"
    )
    extracted = extract_document_bytes(data=md_bytes, extension="md", filename="handbook.md")

    heading_chunks = chunk_extracted_document(extracted, strategy="heading_aware", chunk_size=120, chunk_overlap=20)
    assert len(heading_chunks) >= 2
    assert any("Enterprise" in c.content and "|" in c.content for c in heading_chunks)

    pc_chunks = chunk_extracted_document(extracted, strategy="parent_child", chunk_size=120, chunk_overlap=20)
    parents = [c for c in pc_chunks if c.is_parent_only]
    children = [c for c in pc_chunks if c.parent_chunk_id is not None]
    assert len(parents) >= 1
    assert len(children) >= 1
    assert count_tokens("Annual leave policy") >= 3
