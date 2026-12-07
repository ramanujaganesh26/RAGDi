"""Multi-format document extractors with Docling primary option and deterministic fallbacks."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

import docx
import openpyxl
from bs4 import BeautifulSoup
from pptx import Presentation
from pypdf import PdfReader

from ragdi.core.exceptions import ValidationError
from ragdi.ingestion.extractors.base import ExtractedBlock, ExtractedDocument
from ragdi.observability.logging import get_logger

logger = get_logger(__name__)

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def _try_ocr_image_bytes(image_bytes: bytes) -> str:
    """Attempt local OCR using rapidocr_onnxruntime if installed; never fabricate text."""
    try:
        from rapidocr_onnxruntime import RapidOCR

        engine = RapidOCR()
        result, _ = engine(image_bytes)
        if not result:
            return ""
        return "\n".join(str(line[1]) for line in result if len(line) > 1 and line[1])
    except ImportError:
        return ""
    except Exception as exc:
        logger.warning("ocr_extraction_failed", error=str(exc))
        return ""


def _try_docling_extract(data: bytes, filename: str) -> ExtractedDocument | None:
    """Use Docling when installed and enabled; fall back cleanly if absent or unavailable."""
    try:
        from docling.datamodel.base_models import DocumentStream
        from docling.document_converter import DocumentConverter

        converter = DocumentConverter()
        stream = DocumentStream(name=filename, stream=io.BytesIO(data))
        result = converter.convert(stream)
        doc = result.document
        blocks: list[ExtractedBlock] = []
        headings: list[str] = []

        for item, _level in doc.iterate_items():
            text = getattr(item, "text", None)
            if not text and hasattr(item, "export_to_markdown"):
                text = item.export_to_markdown(doc)
            if not text or not str(text).strip():
                continue
            label = str(getattr(item, "label", "paragraph")).lower()
            page_no: int | None = None
            prov = getattr(item, "prov", None)
            if prov and len(prov) > 0:
                page_no = getattr(prov[0], "page_no", None)

            if "title" in label or "heading" in label:
                headings = [str(text).strip()]
                btype = "heading"
            elif "table" in label:
                btype = "table"
            else:
                btype = "paragraph"

            blocks.append(
                ExtractedBlock(
                    text=str(text).strip(),
                    block_type=btype,
                    page_number=page_no,
                    section_ref=headings[-1] if headings else None,
                    heading_hierarchy=list(headings),
                )
            )
        if blocks:
            return ExtractedDocument(
                parser_name="docling",
                blocks=blocks,
                page_count=len(getattr(doc, "pages", {}) or {}) or None,
                extracted_metadata={"docling": True},
            )
    except ImportError:
        return None
    except Exception as exc:
        logger.warning("docling_fallback_triggered", filename=filename, error=str(exc))
    return None


def extract_pdf(data: bytes, filename: str, *, prefer_docling: bool = True) -> ExtractedDocument:
    if prefer_docling:
        docling_res = _try_docling_extract(data, filename)
        if docling_res is not None:
            return docling_res

    reader = PdfReader(io.BytesIO(data))
    blocks: list[ExtractedBlock] = []
    ocr_pages = 0

    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            # Scanned PDF page fallback: attempt OCR on embedded images
            ocr_texts: list[str] = []
            try:
                for img in page.images:
                    extracted = _try_ocr_image_bytes(img.data)
                    if extracted.strip():
                        ocr_texts.append(extracted.strip())
            except Exception as exc:
                logger.debug("pdf_page_image_ocr_skipped", page=idx, error=str(exc))
            if ocr_texts:
                ocr_pages += 1
                blocks.append(
                    ExtractedBlock(
                        text="\n".join(ocr_texts),
                        block_type="ocr",
                        page_number=idx,
                        section_ref=f"Page {idx} (OCR)",
                    )
                )
            continue

        paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
        for para in paragraphs:
            blocks.append(
                ExtractedBlock(
                    text=para,
                    block_type="paragraph",
                    page_number=idx,
                    section_ref=f"Page {idx}",
                )
            )

    return ExtractedDocument(
        parser_name="pypdf+ocr" if ocr_pages else "pypdf",
        blocks=blocks,
        page_count=len(reader.pages),
        extracted_metadata={"ocr_pages": ocr_pages},
    )


def extract_docx(data: bytes) -> ExtractedDocument:
    document = docx.Document(io.BytesIO(data))
    blocks: list[ExtractedBlock] = []
    headings: list[str] = []

    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = (para.style.name if para.style else "") or ""
        if style_name.lower().startswith("heading"):
            depth = 1
            for ch in style_name:
                if ch.isdigit():
                    depth = int(ch)
                    break
            headings = [*headings[:max(depth - 1, 0)], text]
            blocks.append(
                ExtractedBlock(
                    text=text,
                    block_type="heading",
                    section_ref=text,
                    heading_hierarchy=list(headings),
                )
            )
        else:
            btype = "list" if "list" in style_name.lower() else "paragraph"
            blocks.append(
                ExtractedBlock(
                    text=text,
                    block_type=btype,
                    section_ref=headings[-1] if headings else None,
                    heading_hierarchy=list(headings),
                )
            )

    for tbl_idx, table in enumerate(document.tables, start=1):
        rows_md: list[str] = []
        for r_idx, row in enumerate(table.rows):
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            rows_md.append("| " + " | ".join(cells) + " |")
            if r_idx == 0:
                rows_md.append("| " + " | ".join(["---"] * len(cells)) + " |")
        if rows_md:
            blocks.append(
                ExtractedBlock(
                    text="\n".join(rows_md),
                    block_type="table",
                    section_ref=headings[-1] if headings else f"Table {tbl_idx}",
                    heading_hierarchy=list(headings),
                    metadata={"table_index": tbl_idx},
                )
            )

    return ExtractedDocument(parser_name="python-docx", blocks=blocks)


def extract_pptx(data: bytes) -> ExtractedDocument:
    prs = Presentation(io.BytesIO(data))
    blocks: list[ExtractedBlock] = []

    for slide_num, slide in enumerate(prs.slides, start=1):
        title_text = ""
        if slide.shapes.title and slide.shapes.title.text:
            title_text = slide.shapes.title.text.strip()
        slide_ref = f"Slide {slide_num}: {title_text}" if title_text else f"Slide {slide_num}"
        hierarchy = [slide_ref]

        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = "\n".join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
                if txt:
                    blocks.append(
                        ExtractedBlock(
                            text=txt,
                            block_type="slide",
                            page_number=slide_num,
                            section_ref=slide_ref,
                            heading_hierarchy=hierarchy,
                            metadata={"slide_number": slide_num},
                        )
                    )
            if shape.has_table:
                rows_md: list[str] = []
                for r_idx, row in enumerate(shape.table.rows):
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    rows_md.append("| " + " | ".join(cells) + " |")
                    if r_idx == 0:
                        rows_md.append("| " + " | ".join(["---"] * len(cells)) + " |")
                if rows_md:
                    blocks.append(
                        ExtractedBlock(
                            text="\n".join(rows_md),
                            block_type="table",
                            page_number=slide_num,
                            section_ref=slide_ref,
                            heading_hierarchy=hierarchy,
                            metadata={"slide_number": slide_num},
                        )
                    )
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                blocks.append(
                    ExtractedBlock(
                        text=f"Speaker notes: {notes}",
                        block_type="paragraph",
                        page_number=slide_num,
                        section_ref=f"{slide_ref} (Notes)",
                        heading_hierarchy=hierarchy,
                    )
                )

    return ExtractedDocument(
        parser_name="python-pptx",
        blocks=blocks,
        page_count=len(prs.slides),
    )


def extract_xlsx(data: bytes) -> ExtractedDocument:
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    blocks: list[ExtractedBlock] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_data: list[list[str]] = []
            max_cols = 0
            for row in ws.iter_rows(values_only=True):
                str_row = [str(cell).strip() if cell is not None else "" for cell in row]
                if any(str_row):
                    rows_data.append(str_row)
                    max_cols = max(max_cols, len(str_row))
            if not rows_data:
                continue

            end_col_letter = openpyxl.utils.get_column_letter(max(max_cols, 1))
            cell_range = f"{sheet_name}!A1:{end_col_letter}{len(rows_data)}"
            md_lines: list[str] = []
            for r_idx, r_vals in enumerate(rows_data):
                padded = r_vals + [""] * (max_cols - len(r_vals))
                md_lines.append("| " + " | ".join(padded) + " |")
                if r_idx == 0:
                    md_lines.append("| " + " | ".join(["---"] * max_cols) + " |")

            blocks.append(
                ExtractedBlock(
                    text="\n".join(md_lines),
                    block_type="table",
                    section_ref=cell_range,
                    heading_hierarchy=[sheet_name],
                    metadata={"sheet": sheet_name, "cell_range": cell_range},
                )
            )
    finally:
        wb.close()

    return ExtractedDocument(parser_name="openpyxl", blocks=blocks)


def extract_csv(data: bytes) -> ExtractedDocument:
    text = data.decode("utf-8", errors="replace")
    reader = list(csv.reader(io.StringIO(text)))
    if not reader:
        return ExtractedDocument(parser_name="csv", blocks=[])

    max_cols = max(len(r) for r in reader)
    md_lines: list[str] = []
    for idx, row in enumerate(reader):
        padded = [c.strip() for c in row] + [""] * (max_cols - len(row))
        md_lines.append("| " + " | ".join(padded) + " |")
        if idx == 0:
            md_lines.append("| " + " | ".join(["---"] * max_cols) + " |")

    cell_range = f"CSV!R1C1:R{len(reader)}C{max_cols}"
    return ExtractedDocument(
        parser_name="csv",
        blocks=[
            ExtractedBlock(
                text="\n".join(md_lines),
                block_type="table",
                section_ref=cell_range,
                heading_hierarchy=["CSV Table"],
                metadata={"row_count": len(reader), "cell_range": cell_range},
            )
        ],
    )


def extract_markdown_or_text(data: bytes, extension: str) -> ExtractedDocument:
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    blocks: list[ExtractedBlock] = []
    headings: list[str] = []
    buf: list[str] = []

    def flush_buf() -> None:
        if buf:
            joined = "\n".join(buf).strip()
            if joined:
                btype = "table" if joined.lstrip().startswith("|") else "paragraph"
                blocks.append(
                    ExtractedBlock(
                        text=joined,
                        block_type=btype,
                        section_ref=headings[-1] if headings else "Document Body",
                        heading_hierarchy=list(headings),
                    )
                )
            buf.clear()

    for line in lines:
        if extension == "md":
            match = _MD_HEADING_RE.match(line)
            if match:
                flush_buf()
                level = len(match.group(1))
                heading_text = match.group(2).strip()
                headings = [*headings[:max(level - 1, 0)], heading_text]
                blocks.append(
                    ExtractedBlock(
                        text=heading_text,
                        block_type="heading",
                        section_ref=heading_text,
                        heading_hierarchy=list(headings),
                    )
                )
                continue
        if not line.strip():
            flush_buf()
        else:
            buf.append(line)
    flush_buf()
    return ExtractedDocument(parser_name=f"text-{extension}", blocks=blocks)


def extract_html(data: bytes) -> ExtractedDocument:
    soup = BeautifulSoup(data.decode("utf-8", errors="replace"), "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    blocks: list[ExtractedBlock] = []
    headings: list[str] = []
    for elem in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "table"]):
        if elem.name in {"h1", "h2", "h3", "h4"}:
            txt = elem.get_text(" ", strip=True)
            if txt:
                level = int(elem.name[1])
                headings = [*headings[:max(level - 1, 0)], txt]
                blocks.append(
                    ExtractedBlock(
                        text=txt,
                        block_type="heading",
                        section_ref=txt,
                        heading_hierarchy=list(headings),
                    )
                )
        elif elem.name == "table":
            rows_md: list[str] = []
            for r_idx, tr in enumerate(elem.find_all("tr")):
                cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
                if cells:
                    rows_md.append("| " + " | ".join(cells) + " |")
                    if r_idx == 0:
                        rows_md.append("| " + " | ".join(["---"] * len(cells)) + " |")
            if rows_md:
                blocks.append(
                    ExtractedBlock(
                        text="\n".join(rows_md),
                        block_type="table",
                        section_ref=headings[-1] if headings else "HTML Table",
                        heading_hierarchy=list(headings),
                    )
                )
        else:
            txt = elem.get_text(" ", strip=True)
            if txt:
                blocks.append(
                    ExtractedBlock(
                        text=txt,
                        block_type="list" if elem.name == "li" else "paragraph",
                        section_ref=headings[-1] if headings else "HTML Body",
                        heading_hierarchy=list(headings),
                    )
                )
    return ExtractedDocument(parser_name="beautifulsoup4", blocks=blocks)


def extract_image(data: bytes, extension: str) -> ExtractedDocument:
    ocr_text = _try_ocr_image_bytes(data).strip()
    blocks: list[ExtractedBlock] = []
    metadata: dict[str, Any] = {"ocr_available": bool(ocr_text)}
    if ocr_text:
        blocks.append(
            ExtractedBlock(
                text=ocr_text,
                block_type="ocr",
                section_ref="Image OCR",
                heading_hierarchy=["Image OCR"],
            )
        )
    return ExtractedDocument(
        parser_name="rapidocr" if ocr_text else f"image-{extension}-no-ocr",
        blocks=blocks,
        extracted_metadata=metadata,
    )


def extract_document_bytes(
    *, data: bytes, extension: str, filename: str, prefer_docling: bool = True
) -> ExtractedDocument:
    """Dispatch document extraction by verified file extension."""
    ext = extension.lower().lstrip(".")
    if ext == "pdf":
        return extract_pdf(data, filename, prefer_docling=prefer_docling)
    if ext == "docx":
        return extract_docx(data)
    if ext == "pptx":
        return extract_pptx(data)
    if ext == "xlsx":
        return extract_xlsx(data)
    if ext == "csv":
        return extract_csv(data)
    if ext in {"txt", "md"}:
        return extract_markdown_or_text(data, ext)
    if ext == "html":
        return extract_html(data)
    if ext in {"png", "jpg", "jpeg"}:
        return extract_image(data, ext)
    raise ValidationError(f"No extractor registered for extension '.{ext}'")
