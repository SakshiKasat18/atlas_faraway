"""
dpr_document.py
===============
Normalized Page-Aware Intermediate Document Representation for Atlas Assurance.

This module defines the canonical data structure that ALL downstream extractors
consume. The PDF is parsed ONCE into this representation. Every extractor then
operates on ProcessedDocument pages — no repeated PDF re-parsing.

Key guarantees:
- Page boundaries and page numbers are preserved end-to-end
- OCR fallback is per-page (not whole-document)
- Extraction status is recorded per page (SUCCESS / OCR_FALLBACK / OCR_FAILED / FAILED)
- Tables are represented as normalized rows, not pipe-joined strings
- Image presence is recorded (future visual understanding hook)
- No information is silently dropped: page failures become explicit warnings
- Large DPRs: pages are processed one-at-a-time, not loaded as one giant string
"""

from __future__ import annotations

import datetime
import hashlib
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


# ── Page-Level Extraction Status ─────────────────────────────────────────────

class PageStatus:
    SUCCESS = "SUCCESS"
    OCR_FALLBACK = "OCR_FALLBACK"
    OCR_FAILED = "OCR_FAILED"
    EMPTY = "EMPTY"
    FAILED = "FAILED"


class ImageStatus:
    """Outcome of the diagram/figure OCR pass for a single embedded image."""
    DETECTED = "DETECTED"                    # found, not yet considered
    OCR_TEXT_EXTRACTED = "OCR_TEXT_EXTRACTED"
    OCR_EMPTY = "OCR_EMPTY"                  # OCR ran, produced nothing legible
    OCR_FAILED = "OCR_FAILED"
    OCR_UNAVAILABLE = "OCR_UNAVAILABLE"      # tesseract/poppler not installed
    SKIPPED_TOO_SMALL = "SKIPPED_TOO_SMALL"  # logo/rule/bullet-sized artwork
    SKIPPED_PAGE_SCAN = "SKIPPED_PAGE_SCAN"  # covers the page — page OCR handles it
    SKIPPED_BUDGET = "SKIPPED_BUDGET"        # per-document diagram OCR cap reached


# ── Per-Page Representations ──────────────────────────────────────────────────

@dataclass
class NormalizedTable:
    """A single table extracted from a page."""
    page: int
    table_index: int
    headers: list[str]
    rows: list[list[str]]
    raw_text: str          # original joined text for fallback search
    extraction_method: str  # "pdfplumber_table" | "text_pattern" | "PARTIAL" | "FAILED"
    confidence: float = 1.0
    warnings: list[str] = field(default_factory=list)


@dataclass
class PageImage:
    """Metadata about an image found on a page."""
    page: int
    image_index: int
    bbox: Optional[tuple[float, float, float, float]] = None  # (x0, top, x1, bottom)
    ocr_text: Optional[str] = None  # filled by the diagram OCR pass
    extraction_status: str = ImageStatus.DETECTED
    area_ratio: Optional[float] = None   # fraction of the page this image covers
    ocr_confidence: Optional[float] = None


@dataclass
class ProcessedPage:
    """Complete normalized representation of a single PDF page."""
    page: int
    text: str
    char_count: int
    extraction_method: str   # "pdfplumber" | "pypdf" | "OCR" | "FAILED"
    status: str              # PageStatus.*
    tables: list[NormalizedTable] = field(default_factory=list)
    images: list[PageImage] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ocr_confidence: Optional[float] = None
    native_char_count: int = 0
    ocr_required: bool = False
    ocr_attempted: bool = False
    ocr_succeeded: bool = False
    page_width: float = 0.0    # PDF points
    page_height: float = 0.0   # PDF points

    @property
    def is_readable(self) -> bool:
        return self.status in (PageStatus.SUCCESS, PageStatus.OCR_FALLBACK) and self.char_count >= 30

    @property
    def full_text_with_tables(self) -> str:
        """Combined text + table raw text for pattern matching."""
        parts = [self.text]
        for tbl in self.tables:
            parts.append(tbl.raw_text)
        return "\n".join(parts)

    @property
    def diagram_text(self) -> str:
        """
        Text recovered from embedded figures/diagrams by the image OCR pass.

        Kept OUT of full_text_with_tables on purpose: drawing callouts are noisy
        (stray dimensions, legend fragments) and would corrupt the budget/BOQ
        regexes that scan page text. Consumers opt in explicitly.
        """
        return "\n".join(
            img.ocr_text.strip()
            for img in self.images
            if img.ocr_text and img.ocr_text.strip()
        )


# ── Document-Level Representation ─────────────────────────────────────────────

@dataclass
class DocumentMetadata:
    file_name: str
    file_path: str
    file_size_bytes: int
    sha256: str
    total_pages: int
    pages_processed: int
    pages_failed: int
    text_pages: int
    ocr_pages: int
    table_pages: int
    image_pages: int
    total_chars: int
    processing_time_seconds: float
    ocr_language: str = "eng"
    ocr_table_pages: int = 0      # pages whose tables were recovered from OCR layout
    diagram_pages: int = 0        # pages with at least one OCR'd figure
    diagrams_ocr_count: int = 0   # figures that yielded text
    diagram_text_chars: int = 0
    extraction_warnings: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.datetime.utcnow().isoformat())


@dataclass
class ProcessedDocument:
    """
    The complete normalized intermediate representation of a parsed PDF.
    All downstream extraction consumes this object — never re-reads the PDF.
    """
    metadata: DocumentMetadata
    pages: list[ProcessedPage]

    # Derived convenience accessors
    @property
    def readable_pages(self) -> list[ProcessedPage]:
        return [p for p in self.pages if p.is_readable]

    @property
    def all_text_chunks(self) -> list[dict[str, Any]]:
        """Emit the legacy {'page': N, 'text': str} format consumed by existing extractors."""
        return [
            {
                "page": p.page,
                "text": p.full_text_with_tables,
                "extraction_method": (
                    "OCR" if p.extraction_method == "pytesseract_ocr" else "native_text"
                ),
                "tables": p.tables,
                "diagram_text": p.diagram_text,
            }
            for p in self.pages
        ]

    def page(self, n: int) -> Optional[ProcessedPage]:
        for p in self.pages:
            if p.page == n:
                return p
        return None

    @property
    def full_text(self) -> str:
        """Concatenated readable text — use sparingly, prefer page-level access."""
        return "\n".join(p.full_text_with_tables for p in self.readable_pages)

    def search_pages(self, keyword: str) -> list[ProcessedPage]:
        """Return pages containing the keyword (case-insensitive)."""
        kw = keyword.lower()
        return [p for p in self.pages if kw in p.full_text_with_tables.lower()]

    def to_validation_details(self) -> dict[str, Any]:
        """Produce the structured dict to store in DPRDocument.validation_details."""
        return {
            "total_pages": self.metadata.total_pages,
            "pages_processed": self.metadata.pages_processed,
            "pages_failed": self.metadata.pages_failed,
            "text_pages": self.metadata.text_pages,
            "ocr_pages": self.metadata.ocr_pages,
            "table_pages": self.metadata.table_pages,
            "image_pages": self.metadata.image_pages,
            "total_chars": self.metadata.total_chars,
            "ocr_language": self.metadata.ocr_language,
            "ocr_table_pages": self.metadata.ocr_table_pages,
            "diagram_pages": self.metadata.diagram_pages,
            "diagrams_ocr_count": self.metadata.diagrams_ocr_count,
            "diagram_text_chars": self.metadata.diagram_text_chars,
            "extraction_warnings": self.metadata.extraction_warnings,
            "page_details": [
                {
                    "page": page.page,
                    "native_text_available": page.native_char_count >= 30,
                    "native_text_char_count": page.native_char_count,
                    "text_char_count": page.char_count,
                    "ocr_required": page.ocr_required,
                    "ocr_attempted": page.ocr_attempted,
                    "ocr_succeeded": page.ocr_succeeded,
                    "table_detected": bool(page.tables),
                    "table_source": (
                        "ocr_layout"
                        if page.tables and all(t.extraction_method == "ocr_layout" for t in page.tables)
                        else ("native" if page.tables else None)
                    ),
                    "images_detected": len(page.images),
                    "diagrams_ocr_extracted": sum(
                        1 for i in page.images if i.extraction_status == ImageStatus.OCR_TEXT_EXTRACTED
                    ),
                    "diagram_text_chars": len(page.diagram_text),
                    "extraction_failed": page.status in (PageStatus.FAILED, PageStatus.OCR_FAILED),
                    "extraction_method": (
                        "OCR" if page.extraction_method == "pytesseract_ocr" else "native_text"
                    ),
                    "warnings": page.warnings,
                }
                for page in self.pages
            ],
        }
