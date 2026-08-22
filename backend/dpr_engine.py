"""
dpr_engine.py
=============
Production-Grade Atlas DPR Intelligence Engine — Phase 1D1.

Replaces dpr_pipeline.py as the authoritative pipeline entry point.

Architecture:
  PDF
   ↓ parse_document()          → ProcessedDocument (page-aware, single parse)
   ↓ classify_document()       → DocumentClassification
   ↓ validate_dpr_preflight()  → ValidationResult
   ↓ extract_structured_facts()→ DPRFacts (all extractors, page-level provenance)
   ↓ run_consistency_checks()  → ConsistencyReport
   ↓ evaluate_compliance()     → ComplianceReport (ALL rules, no silent skipping)
   ↓ build_baseline()          → BaselinePayload (persisted by api_router)

Key guarantees:
- Single PDF parse: document parsed once into ProcessedDocument
- No silent page dropping: every failed page is an explicit warning
- No silent rule skipping: every applicable rule appears in findings
- No fabrication: missing values → null / NOT_CHECKED / MISSING
- Page-level provenance on every extracted fact
- OCR: graceful fallback — works if tesseract available, records unavailability if not
- Large DPR support: pages processed incrementally, no giant string concatenation
- DPR classifier: distinguishes project DPR from regulatory orders
"""

from __future__ import annotations

import hashlib
import re
import statistics
import time
import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from dpr_document import (
    ProcessedDocument, ProcessedPage, DocumentMetadata,
    NormalizedTable, PageImage, PageStatus, ImageStatus,
)
from dpr_validator import validate_dpr_preflight
from clearance_validator import validate_clearances_from_pages
from compliance_corpus import evaluate_project_compliance


# ── Constants ─────────────────────────────────────────────────────────────────

MIN_READABLE_CHARS = 30
OCR_TRIGGER_CHARS = 30      # pages with fewer chars trigger OCR attempt
MAX_PAGES_DEFAULT = 1000    # architectural ceiling — not a hard limit
MIN_DPR_CLASSIFICATION_CONFIDENCE = 0.70

OCR_DPI = 200
# Requested in order; only those tesseract actually has installed are used.
# Indian DPRs are commonly bilingual English/Hindi.
OCR_LANGUAGES_PREFERRED = ("eng", "hin")

# ── OCR table recovery (scanned pages have no text layer for pdfplumber) ──────
OCR_TABLE_MIN_COLUMNS = 3    # below this it is prose, not a table
OCR_TABLE_MIN_ROWS = 3       # header + 2 data rows before we call it a table
OCR_TABLE_GAP_FACTOR = 1.5   # column gap, as a multiple of median glyph height

# ── Diagram / figure OCR ──────────────────────────────────────────────────────
DIAGRAM_OCR_DPI = 300        # drawings carry small annotation text
DIAGRAM_MIN_AREA_RATIO = 0.02   # ignore logos, rules, bullets
DIAGRAM_MAX_AREA_RATIO = 0.90   # at this size it IS the page — page OCR covers it
DIAGRAM_OCR_MAX_PER_DOC = 60    # bounds worst-case runtime on drawing-heavy DPRs
DIAGRAM_MIN_TEXT_CHARS = 8      # shorter than this is OCR noise, not a callout


# ══════════════════════════════════════════════════════════════════════════════
# SUBSYSTEM 1: PAGE-AWARE PDF PARSING (Single parse, no repeated re-reads)
# ══════════════════════════════════════════════════════════════════════════════

def parse_document(pdf_path: str, max_pages: int = MAX_PAGES_DEFAULT) -> ProcessedDocument:
    """
    Parse a PDF into a ProcessedDocument — the single canonical representation.
    All downstream extractors consume this object. The PDF file is never re-read.

    Extraction cascade per page:
      1. pdfplumber  (text + table extraction)
      2. pypdf       (fallback text extraction)
      3. pytesseract (OCR — only if text is absent AND tesseract is available)

    Per-page status is recorded. No page is silently dropped.
    """
    t0 = time.time()
    path_obj = Path(pdf_path)
    file_size = path_obj.stat().st_size

    with open(pdf_path, "rb") as fh:
        sha256 = hashlib.sha256(fh.read()).hexdigest()

    pages: list[ProcessedPage] = []
    warnings: list[str] = []
    total_pdf_pages = 0

    # ── Pass 1: pdfplumber (preferred — extracts text AND tables natively) ────
    plumber_pages: dict[int, ProcessedPage] = {}
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            total_pdf_pages = len(pdf.pages)
            limit = min(total_pdf_pages, max_pages)
            for i in range(limit):
                page_num = i + 1
                page_warnings: list[str] = []
                tables: list[NormalizedTable] = []
                images: list[PageImage] = []
                try:
                    p = pdf.pages[i]
                    raw_text = p.extract_text() or ""
                except Exception as pe:
                    warnings.append(f"pdfplumber failed on page {page_num}: {pe}")
                    continue

                # Table extraction — normalize into rows
                try:
                    raw_tables = p.extract_tables() or []
                    for t_idx, tbl in enumerate(raw_tables):
                        if not tbl:
                            continue
                        # Determine if first row looks like headers
                        headers = [str(c or "").strip() for c in tbl[0]] if tbl else []
                        data_rows = [[str(c or "").strip() for c in row] for row in tbl[1:]] if len(tbl) > 1 else []
                        # raw_text representation for pattern matching
                        raw_tbl_text = "\n".join(
                            " | ".join(str(c or "").strip() for c in row)
                            for row in tbl
                        )
                        tables.append(NormalizedTable(
                            page=page_num,
                            table_index=t_idx,
                            headers=headers,
                            rows=data_rows,
                            raw_text=raw_tbl_text,
                            extraction_method="pdfplumber_table",
                            confidence=0.9,
                        ))
                except Exception as te:
                    page_warnings.append(f"Table extraction failed on page {page_num}: {te}")

                # Image metadata
                try:
                    for img_idx, img in enumerate((p.images or [])):
                        images.append(PageImage(
                            page=page_num,
                            image_index=img_idx,
                            bbox=(img.get("x0"), img.get("top"), img.get("x1"), img.get("bottom")),
                            extraction_status=ImageStatus.DETECTED,
                        ))
                except Exception:
                    pass

                combined_text = "\n".join([raw_text] + [table.raw_text for table in tables])
                char_count = len(combined_text.strip())
                status = PageStatus.SUCCESS if char_count >= MIN_READABLE_CHARS else PageStatus.EMPTY

                plumber_pages[page_num] = ProcessedPage(
                    page=page_num,
                    text=raw_text,
                    char_count=char_count,
                    extraction_method="pdfplumber",
                    status=status,
                    tables=tables,
                    images=images,
                    warnings=page_warnings,
                    native_char_count=char_count,
                    ocr_required=char_count < OCR_TRIGGER_CHARS,
                    page_width=float(p.width or 0),
                    page_height=float(p.height or 0),
                )
    except Exception as e:
        warnings.append(f"pdfplumber failed entirely: {e}")

    # ── Pass 2: pypdf fallback for pages with insufficient text ───────────────
    pages_needing_fallback: set[int] = set()
    if plumber_pages:
        pages_needing_fallback = {n for n, pg in plumber_pages.items() if pg.char_count < OCR_TRIGGER_CHARS}
    else:
        # Page count is established by pypdf below before selecting all pages.
        pages_needing_fallback = set()

    pypdf_text: dict[int, str] = {}
    if pages_needing_fallback or not plumber_pages:
        try:
            import pypdf as _pypdf
            reader = _pypdf.PdfReader(pdf_path)
            if total_pdf_pages == 0:
                total_pdf_pages = len(reader.pages)
            if not plumber_pages:
                pages_needing_fallback = set(range(1, min(len(reader.pages), max_pages) + 1))
            else:
                pages_needing_fallback.update(
                    set(range(1, min(len(reader.pages), max_pages) + 1)) - set(plumber_pages)
                )
            for i in range(min(len(reader.pages), max_pages)):
                page_num = i + 1
                if page_num in pages_needing_fallback:
                    try:
                        t = reader.pages[i].extract_text() or ""
                        pypdf_text[page_num] = t
                    except Exception as pe:
                        pypdf_text[page_num] = ""
                        warnings.append(f"pypdf failed on page {page_num}: {pe}")
        except Exception as e:
            warnings.append(f"pypdf fallback failed: {e}")

    # ── Merge: build canonical page list ─────────────────────────────────────
    all_page_nums = sorted(plumber_pages.keys()) if plumber_pages else list(range(1, min(total_pdf_pages or 1, max_pages) + 1))

    for page_num in all_page_nums:
        if page_num in plumber_pages:
            pg = plumber_pages[page_num]
            # Try pypdf upgrade for thin pages
            if pg.char_count < OCR_TRIGGER_CHARS and page_num in pypdf_text:
                upgraded = pypdf_text[page_num]
                if len(upgraded.strip()) > pg.char_count:
                    pg.text = upgraded
                    pg.char_count = len(upgraded.strip())
                    pg.extraction_method = "pypdf_fallback"
                    pg.status = PageStatus.SUCCESS if pg.char_count >= MIN_READABLE_CHARS else PageStatus.EMPTY
            pages.append(pg)
        else:
            # pdfplumber never saw this page — use pypdf or record failure
            fallback_text = pypdf_text.get(page_num, "")
            char_count = len(fallback_text.strip())
            pages.append(ProcessedPage(
                page=page_num,
                text=fallback_text,
                char_count=char_count,
                extraction_method="pypdf_fallback",
                status=PageStatus.SUCCESS if char_count >= MIN_READABLE_CHARS else PageStatus.EMPTY,
                warnings=[f"pdfplumber did not process page {page_num}"],
                native_char_count=char_count,
                ocr_required=char_count < OCR_TRIGGER_CHARS,
            ))

    # ── Pass 3: OCR for still-empty pages (if tesseract + poppler available) ──
    ocr_pages_count = 0
    ocr_table_pages = 0
    diagrams_ocr_count = 0
    ocr_language = "unavailable"
    ocr_available = _check_ocr_available()
    if not ocr_available:
        empty_pages = [pg for pg in pages if pg.char_count < OCR_TRIGGER_CHARS]
        if empty_pages:
            warnings.append(
                f"{len(empty_pages)} page(s) have insufficient text but OCR is unavailable "
                f"(tesseract/poppler not installed). These pages are recorded as EMPTY."
            )
        for pg in empty_pages:
            pg.status = PageStatus.FAILED
            pg.warnings.append("OCR required but unavailable")
        for pg in pages:
            for img in pg.images:
                img.extraction_status = ImageStatus.OCR_UNAVAILABLE
    else:
        ocr_language = _ocr_language()
        for pg in pages:
            if pg.char_count < OCR_TRIGGER_CHARS:
                pg.ocr_required = True
                pg.ocr_attempted = True
                ocr_text, ocr_conf, ocr_ok, ocr_data = _ocr_page(pdf_path, pg.page)
                if ocr_ok and len(ocr_text.strip()) >= MIN_READABLE_CHARS:
                    pg.text = ocr_text
                    pg.char_count = len(ocr_text.strip())
                    pg.extraction_method = "pytesseract_ocr"
                    pg.status = PageStatus.OCR_FALLBACK
                    pg.ocr_confidence = ocr_conf
                    pg.ocr_succeeded = True
                    ocr_pages_count += 1

                    # A scanned page has no text layer, so pdfplumber found no
                    # tables here. Recover them from the OCR word geometry.
                    if not pg.tables and ocr_data:
                        recovered = _tables_from_ocr_data(ocr_data, pg.page)
                        if recovered:
                            pg.tables = recovered
                            ocr_table_pages += 1
                else:
                    pg.status = PageStatus.OCR_FAILED
                    pg.warnings.append(f"OCR attempted but failed on page {pg.page}")

        missing_langs = _missing_ocr_languages()
        if missing_langs and ocr_pages_count:
            warnings.append(
                f"OCR ran in '{ocr_language}'. Language pack(s) {', '.join(missing_langs)} "
                f"are not installed, so non-Latin script on scanned pages was not read "
                f"correctly. Install with: brew install tesseract-lang"
            )

        # ── Pass 4: OCR embedded figures/diagrams ─────────────────────────────
        try:
            diagrams_ocr_count, diagram_warnings = _ocr_diagrams(pdf_path, pages)
            warnings.extend(diagram_warnings)
        except Exception as e:
            warnings.append(f"Diagram OCR pass failed: {e}")

    # ── Compile statistics ────────────────────────────────────────────────────
    pages_processed = len(pages)
    pages_failed = sum(1 for pg in pages if pg.status in (PageStatus.FAILED, PageStatus.OCR_FAILED))
    text_pages = sum(1 for pg in pages if pg.extraction_method in ("pdfplumber", "pypdf_fallback") and pg.is_readable)
    table_pages = sum(1 for pg in pages if pg.tables)
    image_pages = sum(1 for pg in pages if pg.images)
    total_chars = sum(pg.char_count for pg in pages)
    diagram_pages = sum(1 for pg in pages if pg.diagram_text)
    diagram_text_chars = sum(len(pg.diagram_text) for pg in pages)

    meta = DocumentMetadata(
        file_name=Path(pdf_path).name,
        file_path=pdf_path,
        file_size_bytes=file_size,
        sha256=sha256,
        total_pages=total_pdf_pages or pages_processed,
        pages_processed=pages_processed,
        pages_failed=pages_failed,
        text_pages=text_pages,
        ocr_pages=ocr_pages_count,
        table_pages=table_pages,
        image_pages=image_pages,
        total_chars=total_chars,
        processing_time_seconds=round(time.time() - t0, 3),
        ocr_language=ocr_language,
        ocr_table_pages=ocr_table_pages,
        diagram_pages=diagram_pages,
        diagrams_ocr_count=diagrams_ocr_count,
        diagram_text_chars=diagram_text_chars,
        extraction_warnings=warnings,
    )

    return ProcessedDocument(metadata=meta, pages=pages)


def _check_ocr_available() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        # Also need poppler for pdf2image
        import subprocess
        result = subprocess.run(["which", "pdftoppm"], capture_output=True)
        return result.returncode == 0
    except Exception:
        return False


@lru_cache(maxsize=1)
def _ocr_language() -> str:
    """
    Tesseract language string, built from what is actually installed.

    Indian DPRs are routinely bilingual, so Devanagari is requested whenever the
    traineddata is present. Asking for a language tesseract does not have makes
    it fail outright, hence the availability check rather than a hardcoded
    "eng+hin". Install the rest with: brew install tesseract-lang
    """
    try:
        import pytesseract
        available = set(pytesseract.get_languages(config=""))
    except Exception:
        return "eng"
    langs = [code for code in OCR_LANGUAGES_PREFERRED if code in available]
    return "+".join(langs) if langs else "eng"


@lru_cache(maxsize=1)
def _missing_ocr_languages() -> tuple[str, ...]:
    """Preferred languages that are NOT installed — reported as a warning."""
    installed = set(_ocr_language().split("+"))
    return tuple(code for code in OCR_LANGUAGES_PREFERRED if code not in installed)


def _ocr_page(
    pdf_path: str, page_num: int
) -> tuple[str, Optional[float], bool, Optional[dict]]:
    """
    Run OCR on a single page.

    Returns (text, confidence, success, word_data). `word_data` is the raw
    tesseract TSV dict — it carries per-word bounding boxes, which is what makes
    table recovery possible on scanned pages that have no text layer.
    """
    try:
        from pdf2image import convert_from_path
        import pytesseract
        imgs = convert_from_path(
            pdf_path, first_page=page_num, last_page=page_num, dpi=OCR_DPI
        )
        if not imgs:
            return "", None, False, None
        img = imgs[0]
        lang = _ocr_language()
        data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
        text = pytesseract.image_to_string(img, lang=lang)
        confs = [c for c in data.get("conf", []) if isinstance(c, (int, float)) and c >= 0]
        conf = round(sum(confs) / len(confs) / 100.0, 3) if confs else None
        return text, conf, True, data
    except Exception:
        return "", None, False, None


def _tables_from_ocr_data(data: dict, page_num: int) -> list[NormalizedTable]:
    """
    Recover tables from a scanned page using OCR word geometry.

    pdfplumber finds nothing on a scanned page because there is no text layer,
    so a rate schedule or BOQ on such a page used to arrive as flat prose. Here
    the per-word bounding boxes from tesseract are regrouped into rows, split
    into cells at wide horizontal gaps, and runs of similarly-shaped lines are
    emitted as tables.

    Geometry-inferred, so confidence is deliberately low and every table carries
    a warning — this is a recovery path, not a substitute for a real text layer.
    """
    texts = data.get("text") or []
    words: list[dict[str, Any]] = []
    for i in range(len(texts)):
        token = (texts[i] or "").strip()
        if not token:
            continue
        try:
            if float(data["conf"][i]) < 0:
                continue
            left, width = int(data["left"][i]), int(data["width"][i])
            words.append({
                "text": token,
                "left": left,
                "right": left + width,
                "top": int(data["top"][i]),
                "height": int(data["height"][i]),
                "line": (
                    int(data["block_num"][i]),
                    int(data["par_num"][i]),
                    int(data["line_num"][i]),
                ),
            })
        except (KeyError, IndexError, TypeError, ValueError):
            continue

    if not words:
        return []

    median_height = statistics.median(w["height"] for w in words) or 1
    gap_threshold = max(OCR_TABLE_GAP_FACTOR * median_height, 1.0)

    grouped: dict[tuple, list[dict]] = {}
    for w in words:
        grouped.setdefault(w["line"], []).append(w)

    lines = []
    for line_words in grouped.values():
        line_words.sort(key=lambda w: w["left"])
        lines.append({"top": min(w["top"] for w in line_words), "words": line_words})
    lines.sort(key=lambda ln: ln["top"])

    def _segment_count(line: dict) -> int:
        """How many gap-separated runs this line has — a cheap table-ness test."""
        count = 1
        for prev, nxt in zip(line["words"], line["words"][1:]):
            if nxt["left"] - prev["right"] > gap_threshold:
                count += 1
        return count

    def _columns_for_block(block: list[dict]) -> list[tuple[int, int]]:
        """
        Column x-ranges shared by the WHOLE block, by whitespace projection.

        Splitting each line independently (the previous approach) let every row
        invent its own column count, so cells never lined up: a scanned header
        came back as one merged cell while the row beneath it produced five.
        Projecting the ink of all rows onto the x-axis and cutting at the
        vertical whitespace that runs through the entire block gives one set of
        boundaries that every row is then assigned into.
        """
        intervals = sorted(
            (w["left"], w["right"]) for ln in block for w in ln["words"]
        )
        merged: list[list[int]] = []
        for left, right in intervals:
            if merged and left - merged[-1][1] <= gap_threshold:
                merged[-1][1] = max(merged[-1][1], right)
            else:
                merged.append([left, right])
        return [(lo, hi) for lo, hi in merged]

    def _rows_for_block(block: list[dict], columns: list[tuple[int, int]]) -> list[list[str]]:
        out: list[list[str]] = []
        for ln in block:
            cells = [[] for _ in columns]
            for w in ln["words"]:
                centre = (w["left"] + w["right"]) / 2.0
                index = next(
                    (i for i, (lo, hi) in enumerate(columns) if lo <= centre <= hi),
                    None,
                )
                if index is None:
                    # Nearest column wins for a word straddling a boundary.
                    index = min(
                        range(len(columns)),
                        key=lambda i: min(abs(centre - columns[i][0]), abs(centre - columns[i][1])),
                    )
                cells[index].append(w["text"])
            out.append([" ".join(c) for c in cells])
        return out

    tables: list[NormalizedTable] = []

    def _flush(block: list[dict]) -> None:
        if len(block) < OCR_TABLE_MIN_ROWS:
            return
        columns = _columns_for_block(block)
        if len(columns) < OCR_TABLE_MIN_COLUMNS:
            return
        rows = _rows_for_block(block, columns)
        if not rows:
            return
        tables.append(NormalizedTable(
            page=page_num,
            table_index=len(tables),
            headers=rows[0],
            rows=rows[1:],
            raw_text="\n".join(" | ".join(r) for r in rows),
            extraction_method="ocr_layout",
            confidence=0.5,
            warnings=[
                "Table geometry inferred from OCR word positions — verify against the source page."
            ],
        ))

    block: list[dict] = []
    for ln in lines:
        if _segment_count(ln) >= OCR_TABLE_MIN_COLUMNS:
            block.append(ln)
        else:
            _flush(block)
            block = []
    _flush(block)

    return tables


def _ocr_diagrams(pdf_path: str, pages: list[ProcessedPage]) -> tuple[int, list[str]]:
    """
    OCR embedded figures — alignment plans, cross-sections, L-sections, charts —
    and store the recovered text on each PageImage.

    Only genuine sub-page figures are considered. An image covering the whole
    page IS the page (a scan), and the page OCR pass already read it; re-OCRing
    it here would double the cost of every scanned DPR for no new text.

    Returns (figures_with_text, warnings).
    """
    from pdf2image import convert_from_path
    import pytesseract

    lang = _ocr_language()
    budget = DIAGRAM_OCR_MAX_PER_DOC
    extracted = 0
    warnings: list[str] = []

    for pg in pages:
        if not pg.images:
            continue
        page_area = (pg.page_width or 0) * (pg.page_height or 0)

        # Classify every image before rendering anything — rendering is the
        # expensive part and most pages turn out to have no real figure.
        candidates: list[PageImage] = []
        for img in pg.images:
            if page_area <= 0 or not img.bbox or any(v is None for v in img.bbox):
                img.extraction_status = ImageStatus.DETECTED
                continue
            x0, top, x1, bottom = img.bbox
            ratio = abs((x1 - x0) * (bottom - top)) / page_area
            img.area_ratio = round(ratio, 4)
            if ratio >= DIAGRAM_MAX_AREA_RATIO:
                img.extraction_status = ImageStatus.SKIPPED_PAGE_SCAN
            elif ratio < DIAGRAM_MIN_AREA_RATIO:
                img.extraction_status = ImageStatus.SKIPPED_TOO_SMALL
            else:
                candidates.append(img)

        if not candidates:
            continue
        if budget <= 0:
            for img in candidates:
                img.extraction_status = ImageStatus.SKIPPED_BUDGET
            continue

        try:
            rendered = convert_from_path(
                pdf_path, first_page=pg.page, last_page=pg.page, dpi=DIAGRAM_OCR_DPI
            )
        except Exception as e:
            for img in candidates:
                img.extraction_status = ImageStatus.OCR_FAILED
            warnings.append(f"Diagram render failed on page {pg.page}: {e}")
            continue

        if not rendered:
            for img in candidates:
                img.extraction_status = ImageStatus.OCR_FAILED
            continue

        canvas = rendered[0]
        scale = DIAGRAM_OCR_DPI / 72.0   # pdfplumber bboxes are in PDF points
        for img in candidates:
            if budget <= 0:
                img.extraction_status = ImageStatus.SKIPPED_BUDGET
                continue
            budget -= 1

            x0, top, x1, bottom = img.bbox
            box = (
                max(0, int(x0 * scale)),
                max(0, int(top * scale)),
                min(canvas.width, int(x1 * scale)),
                min(canvas.height, int(bottom * scale)),
            )
            if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                img.extraction_status = ImageStatus.SKIPPED_TOO_SMALL
                continue

            try:
                text = pytesseract.image_to_string(canvas.crop(box), lang=lang) or ""
            except Exception:
                img.extraction_status = ImageStatus.OCR_FAILED
                continue

            cleaned = "\n".join(line.strip() for line in text.splitlines() if line.strip())
            if len(cleaned) >= DIAGRAM_MIN_TEXT_CHARS:
                img.ocr_text = cleaned
                img.extraction_status = ImageStatus.OCR_TEXT_EXTRACTED
                extracted += 1
            else:
                img.extraction_status = ImageStatus.OCR_EMPTY

    return extracted, warnings


# ══════════════════════════════════════════════════════════════════════════════
# SUBSYSTEM 2: DPR CLASSIFICATION
# ══════════════════════════════════════════════════════════════════════════════

# Keywords that indicate a REGULATORY / ADMINISTRATIVE document (not a project DPR)
REGULATORY_SIGNALS = [
    (r"\bkerc\b|\bcerc\b|\berda\b|\bserc\b", "Electricity Regulatory Commission"),
    (r"\bannual\s+performance\s+review\b|\bapr\b.*\barr\b|\barr\b.*\bapr\b", "Annual Performance Review / ARR tariff"),
    (r"\btariff\s+order\b|\btariff\s+petition\b|\btariff\s+revision\b", "Tariff Order/Petition"),
    (r"\bdistribution\s+licensee\b|\belectricity\s+act\s+2003\b", "Electricity Licensee Regulatory"),
    (r"\bop\s+no\.\s*\d+/\d+\b", "Regulatory OP Case Number"),
    (r"\bjudicial\s+order\b|\bhigh\s+court\b|\bsupreme\s+court\b", "Court Order"),
    (r"\bnotification\s+no\b|\bgazette\b|\bofficial\s+gazette\b", "Gazette/Notification"),
    (r"\bminutes\s+of\s+(meeting|the)\b|\bcommittee\s+resolution\b", "Meeting Minutes"),
    (r"\baudited\s+accounts\b|\bbalance\s+sheet\b|\bprofit\s+and\s+loss\b", "Audited Financial Accounts"),
]

# Signals that CONFIRM a document is a single project DPR
DPR_SIGNALS = [
    "detailed project report", "dpr", "epc contractor", "package no",
    "bill of quantities", "boq", "milestone", "chainage", "sanctioned cost",
    "commencement date", "completion date", "project location",
    "implementing agency", "right of way", "geotechnical", "soil investigation",
    # Added after a full NHAI DPR — project title, authority, contractor, BOQ,
    # milestones and all five section-coverage flags present — scored only 3
    # signals and was held for manual review. These name DPR document structure
    # and project administration specifically; generic infrastructure prose does
    # not carry them, so the borderline band stays where it belongs.
    "name of project", "project title", "scope of work", "abstract of cost",
    "estimated cost", "project cost", "schedule of rates", "land acquisition",
    "environmental clearance", "technical specification", "executive summary",
    "morth", "nhai", "irc:", "defect liability",
]

def classify_document(doc: ProcessedDocument) -> dict[str, Any]:
    """
    Classify a document as:
      VALID_PROJECT_DPR              - single infrastructure project DPR
      NON_DPR_INFRASTRUCTURE_DOCUMENT - valid infra domain but not a project DPR
      INVALID_DOCUMENT               - not infrastructure-related

    Returns a classification dict with is_valid_dpr, document_type, confidence, reason.
    """
    # Use first 15 pages + any section that mentions DPR keywords
    sample_pages = doc.pages[:15]
    sample_text = "\n".join(pg.full_text_with_tables for pg in sample_pages).lower()

    # 1. Check for regulatory/admin document signals
    regulatory_matches = []
    for pattern, label in REGULATORY_SIGNALS:
        if re.search(pattern, sample_text, re.IGNORECASE):
            regulatory_matches.append(label)

    # 2. Check for DPR signals
    dpr_signal_count = sum(1 for s in DPR_SIGNALS if s.lower() in sample_text)

    # Decision logic
    if regulatory_matches and dpr_signal_count < 3:
        return {
            "is_valid_dpr": False,
            "document_type": "NON_DPR_INFRASTRUCTURE_DOCUMENT",
            "confidence": 0.90,
            "reason": f"Document matches regulatory/administrative patterns: {', '.join(regulatory_matches[:3])}. "
                      f"Insufficient project DPR signals ({dpr_signal_count}/8 minimum).",
            "regulatory_signals_found": regulatory_matches,
            "dpr_signal_count": dpr_signal_count,
        }

    if dpr_signal_count >= 4:
        confidence = min(0.95, 0.60 + (dpr_signal_count * 0.05))
        return {
            "is_valid_dpr": True,
            "document_type": "VALID_PROJECT_DPR",
            "confidence": round(confidence, 2),
            "reason": f"Document contains {dpr_signal_count} DPR-specific signals.",
            "regulatory_signals_found": regulatory_matches,
            "dpr_signal_count": dpr_signal_count,
        }

    # Borderline — let preflight validator decide
    return {
        "is_valid_dpr": None,   # deferred to preflight
        "document_type": "UNCERTAIN",
        "confidence": 0.50,
        "reason": f"Borderline document: {dpr_signal_count} DPR signals, {len(regulatory_matches)} regulatory signals. Deferring to section coverage check.",
        "regulatory_signals_found": regulatory_matches,
        "dpr_signal_count": dpr_signal_count,
    }


# ══════════════════════════════════════════════════════════════════════════════
# SUBSYSTEM 3: STRUCTURED FACT EXTRACTION (all page-provenance aware)
# ══════════════════════════════════════════════════════════════════════════════

def _source_method(page: dict, table: bool = False) -> Optional[str]:
    if table:
        return "table"
    if not page or not page.get("extraction_method"):
        return None
    return "OCR" if page.get("extraction_method") == "OCR" else "native_text"


def _normalize_doubled_line(line: str) -> str:
    pairs = sum(1 for i in range(0, len(line) - 1, 2) if line[i] == line[i + 1])
    if pairs >= 4 and pairs / max(1, len(line) // 2) > 0.35:
        return re.sub(r"(.)\1", r"\1", line)
    return line


# ══════════════════════════════════════════════════════════════════════════════
# SUBSYSTEM 3A: MONEY NORMALIZATION (single path for every rupee figure)
# ══════════════════════════════════════════════════════════════════════════════

class MoneyUnit:
    CRORE = "CRORE"
    LAKH = "LAKH"
    RUPEES = "RUPEES"
    UNKNOWN = "UNKNOWN"


RUPEES_PER = {
    MoneyUnit.CRORE: 1_00_00_000.0,
    MoneyUnit.LAKH: 1_00_000.0,
    MoneyUnit.RUPEES: 1.0,
}

_UNIT_WORDS = (
    (MoneyUnit.CRORE, re.compile(r"\bcrores?\b|\bcr\.?\b|\bkoti\b", re.IGNORECASE)),
    (MoneyUnit.LAKH, re.compile(r"\blakhs?\b|\blacs?\b|\blakhs\b", re.IGNORECASE)),
    (MoneyUnit.RUPEES, re.compile(r"\brupees\b|\brs\.?\b|\binr\b|₹", re.IGNORECASE)),
)

# 80,00,000 — the Indian grouping is itself proof the figure is in rupees.
_INDIAN_GROUPING = re.compile(r"\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?")
# 8,000,000 — western grouping, same conclusion.
_WESTERN_GROUPING = re.compile(r"\d{1,3}(?:,\d{3}){2,}(?:\.\d+)?")

# A bare number at or above this is a rupee figure, not a crore figure: no Indian
# infrastructure project is sanctioned at ₹1 lakh crore in a line item.
_RUPEE_MAGNITUDE_FLOOR = 1_00_000.0


def _unit_from_words(text: str) -> Optional[str]:
    """First currency unit named in `text`, or None. Crore/lakh beat a bare 'Rs.'."""
    if not text:
        return None
    for unit, pattern in _UNIT_WORDS:
        if unit is MoneyUnit.RUPEES:
            continue
        if pattern.search(text):
            return unit
    for unit, pattern in _UNIT_WORDS:
        if unit is MoneyUnit.RUPEES and pattern.search(text):
            # "Rs." alone only tells us the currency, not the scale — a figure
            # written "Rs. 50" could be 50 rupees or a 50-in-lakhs column cell.
            return None
    return None


def parse_inr(
    raw: Any,
    unit_hint: str = "",
    context: str = "",
) -> Optional[dict[str, Any]]:
    """
    Normalize one money figure into a single canonical record.

        RAW VALUE → UNIT DETECTION → NORMALIZED INR → CANONICAL Cr VALUE

    `unit_hint` is the authoritative scale carrier — a column header such as
    "Amount (Rs. Lakh)". `context` is the surrounding sentence, used only when
    the hint names nothing.

    Returns None when the input holds no number at all. Otherwise every caller
    gets the same shape, including the case that matters most:

        unit == UNKNOWN  →  value_cr is None

    An unlabelled "50" is NOT silently promoted to ₹50 crore. Guessing there is
    what turned "Rs. 80,00,000" into ₹8,000,000 crore — a 10^7 error on the
    number the authority sanctions the project against. When the unit cannot be
    established the caller must record the figure as unresolved, not invent one.
    """
    text = str(raw if raw is not None else "").strip()
    if not text:
        return None

    # Take the first numeric token rather than stripping every non-digit: the
    # period in "Rs." would otherwise be swallowed into the number and turn
    # "Rs. 50" into 0.50.
    num_match = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    if not num_match:
        return None
    num_text = num_match.group(0)
    try:
        value = float(num_text.replace(",", ""))
    except ValueError:
        return None

    # Precedence matters. An adjacent unit word or column header is the stated
    # scale. Failing that, the digit grouping of the number itself outranks any
    # unit word merely floating in the surrounding sentence — "Rs. 45,00,00,000
    # (Rupees Forty Five Crore)" is a rupee figure whose context happens to spell
    # the crore reading out in words.
    unit = _unit_from_words(unit_hint)
    basis = "explicit_unit_word" if unit else None

    if unit is None:
        if _INDIAN_GROUPING.search(num_text):
            unit, basis = MoneyUnit.RUPEES, "indian_digit_grouping"
        elif _WESTERN_GROUPING.search(num_text):
            unit, basis = MoneyUnit.RUPEES, "western_digit_grouping"
        elif (context_unit := _unit_from_words(context)) is not None:
            unit, basis = context_unit, "context_unit_word"
        elif value >= _RUPEE_MAGNITUDE_FLOOR:
            unit, basis = MoneyUnit.RUPEES, "magnitude"
        else:
            unit, basis = MoneyUnit.UNKNOWN, "no_unit_marker"

    if unit == MoneyUnit.UNKNOWN:
        normalized_inr = None
        value_cr = None
        confidence = 0.0
    else:
        normalized_inr = value * RUPEES_PER[unit]
        value_cr = round(normalized_inr / 1_00_00_000.0, 4)
        confidence = 1.0 if basis == "explicit_unit_word" else 0.7

    return {
        "raw_value": text,
        "value": value,
        "unit": unit,
        "basis": basis,
        "normalized_inr": normalized_inr,
        "value_cr": value_cr,
        "confidence": confidence,
    }


def _extract_budget_detailed(pages: list[dict]) -> dict[str, Any]:
    """
    Extract the sanctioned budget, preserving the full normalization trail:

        raw_value → unit → normalized_inr → value_cr, with page + evidence.

    A candidate whose unit cannot be established is NOT converted. It is
    recorded as an unresolved candidate and the scan continues, so a later
    unit-qualified figure wins over an earlier bare number. If nothing resolves,
    the caller gets value_cr=None plus the unresolved candidates — an honest
    "could not determine" rather than a fabricated crore value.
    """
    budget_regex = re.compile(
        r'(?:sanctioned\s+cost|total\s+(?:estimated\s+)?(?:project|package)\s+cost'
        r'|financial\s+summary\s+total|declared\s+executive\s+summary\s+cost|planning\s+cost'
        r'|estimated\s+(?:project|package)?\s*cost|project\s+cost|contract\s+value'
        r'|sanctioned\s+budget|cost\s+of\s+work|budget)'
        r'(?:\s+(?:of|is))?[\s:\-=]*[^\d\n]{0,4}'
        r'((?:rs\.?|inr|₹)?\s*[\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|lakhs?|lacs?)?',
        re.IGNORECASE
    )
    generic_cr_regex = re.compile(
        r'((?:rs\.?|inr|₹)\s*[\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|lakhs?|lacs?)\b',
        re.IGNORECASE
    )

    # Cost abstracts state the unit once, in the table title — "TOTAL PROJECT
    # COST 102.62" under a heading reading "(Amount in Rs. Lakh)". The unit is
    # declared for the page, not repeated on the line.
    page_unit_declaration = re.compile(
        r'(?:amount|figures?|cost|value|all\s+figures?|rs\.?|₹)\s*'
        r'(?:are\s+)?(?:in|:)\s*(?:rs\.?\s*)?(crores?|cr\.?|lakhs?|lacs?)\b',
        re.IGNORECASE,
    )

    unresolved: list[dict[str, Any]] = []

    def _scan(regex: re.Pattern) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for p in pages:
            txt = p.get("text", "")
            declared = page_unit_declaration.search(txt)
            page_unit = declared.group(1) if declared else ""
            for m in regex.finditer(txt):
                amount_text = m.group(1)
                unit_word = m.group(2) or page_unit
                snippet = txt[max(0, m.start() - 30): min(len(txt), m.end() + 50)].strip()
                money = parse_inr(amount_text, unit_hint=unit_word, context=snippet)
                if money is None:
                    continue
                record = {
                    **money,
                    "page": p.get("page"),
                    "snippet": snippet,
                    "extraction_method": _source_method(p),
                }
                if money["unit"] == MoneyUnit.UNKNOWN:
                    if len(unresolved) < 5:
                        unresolved.append(record)
                    continue
                found.append(record)
        return found

    candidates = _scan(budget_regex)
    if not candidates:
        candidates = _scan(generic_cr_regex)
    unique_candidates: list[dict[str, Any]] = []
    for candidate in candidates:
        if not any(existing["page"] == candidate["page"] and existing["value_cr"] == candidate["value_cr"] for existing in unique_candidates):
            unique_candidates.append(candidate)
    resolved = None
    if unique_candidates:
        frequencies: dict[float, int] = {}
        for candidate in unique_candidates:
            value = round(float(candidate["value_cr"]), 2)
            frequencies[value] = frequencies.get(value, 0) + 1
        preferred = max(frequencies, key=lambda value: (frequencies[value], -next(i for i, item in enumerate(unique_candidates) if round(float(item["value_cr"]), 2) == value)))
        resolved = next(item for item in unique_candidates if round(float(item["value_cr"]), 2) == preferred)

    if resolved is None:
        return {
            "value_cr": None,
            "page": None,
            "snippet": None,
            "raw_value": None,
            "unit": MoneyUnit.UNKNOWN if unresolved else None,
            "basis": "no_unit_marker" if unresolved else "not_found",
            "normalized_inr": None,
            "confidence": 0.0,
            "extraction_method": None,
            "unresolved_candidates": unresolved,
            "reason": (
                "Budget figures were found but none stated a unit (crore/lakh/rupees), "
                "so no value could be normalized without guessing."
                if unresolved else
                "No sanctioned cost / project cost statement was found."
            ),
        }

    distinct_values = sorted({round(float(item["value_cr"]), 4) for item in unique_candidates})
    return {
        **resolved,
        "unresolved_candidates": unresolved,
        "candidates": unique_candidates,
        "conflicting_values_cr": distinct_values if len(distinct_values) > 1 else [],
        "reason": None,
    }


def _extract_budget(pages: list[dict]) -> tuple[Optional[float], Optional[int], Optional[str]]:
    """Extract sanctioned budget in Crore with page provenance (legacy tuple API)."""
    detail = _extract_budget_detailed(pages)
    return detail["value_cr"], detail["page"], detail["snippet"]


def _extract_financial_summary(pages: list[dict], selected_budget_cr: Optional[float]) -> dict[str, Any]:
    """Extract a labelled subtotal/add-on/total reconciliation from one table."""
    if selected_budget_cr is None:
        return {}
    for page in pages:
        for table in page.get("tables") or []:
            headers = [str(header or "") for header in (getattr(table, "headers", None) or [])]
            if len(headers) < 2:
                continue
            unit_hint = " ".join(headers[1:])
            values: dict[str, float] = {}
            evidence: dict[str, str] = {}
            for row in getattr(table, "rows", None) or []:
                if len(row) < 2:
                    continue
                label = re.sub(r"\s+", " ", str(row[0] or "").strip()).lower()
                raw = str(row[1] or "").strip()
                money = parse_inr(raw, unit_hint=unit_hint, context=" | ".join(str(cell or "") for cell in row))
                if not money or money.get("value_cr") is None:
                    continue
                key = None
                if "boq subtotal" in label or "direct cost subtotal" in label:
                    key = "direct_subtotal_cr"
                elif "contingency" in label:
                    key = "contingency_cr"
                elif "tax" in label or "statutory allowance" in label:
                    key = "taxes_cr"
                elif label == "total" or ("total" in label and ("project cost" in label or "package cost" in label)):
                    key = "total_cr"
                if key:
                    values[key] = float(money["value_cr"])
                    evidence[key] = " | ".join(str(cell or "") for cell in row)
            if "direct_subtotal_cr" not in values or "total_cr" not in values:
                continue
            if abs(values["total_cr"] - selected_budget_cr) / max(selected_budget_cr, 1) > 0.01:
                continue
            additions = sum(value for key, value in values.items() if key not in {"direct_subtotal_cr", "total_cr"})
            reconciled = round(values["direct_subtotal_cr"] + additions, 4)
            return {**values, "reconciled_total_cr": reconciled, "page": page.get("page"), "evidence": evidence}
    subtotal_pattern = re.compile(
        r'(?:direct\s+)?boq\s+subtotal[^\d\n]{0,60}([\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|lakhs?|lacs?)',
        re.IGNORECASE,
    )
    for page in pages:
        match = subtotal_pattern.search(page.get("text", ""))
        if match:
            money = parse_inr(match.group(1), unit_hint=match.group(2), context=match.group(0))
            if money and money.get("value_cr") is not None:
                return {"direct_subtotal_cr": float(money["value_cr"]), "page": page.get("page"), "evidence": {"direct_subtotal_cr": match.group(0)}}
    return {}


def _extract_timeline_and_dates(pages: list[dict]) -> dict[str, Any]:
    """Extract duration, commencement date, target completion date with provenance."""
    duration_regex = re.compile(
        r'(?:duration|completion\s+period|time\s+period|project\s+timeline'
        r'|construction\s+period|contract\s+period|implementation\s+period)'
        r'(?:\s+of)?[\s:\-=]+(\d+)\s*(months?|years?|days?)',
        re.IGNORECASE
    )
    # Date patterns: dd/mm/yyyy, dd-mm-yyyy, yyyy-mm-dd, "1st April 2024", "April 2024"
    date_regex = re.compile(
        r'\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})\b'         # dd/mm/yyyy
        r'|\b(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})\b'         # yyyy-mm-dd
        r'|\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{4})\b',
        re.IGNORECASE
    )
    commencement_ctx = re.compile(
        r'(?:commencement\s+date|(?:baseline|planned|project)\s+start|start\s+date|date\s+of\s+commencement|appointed\s+date)'
        r'[\s:\-=]*([^\n]{5,40})',
        re.IGNORECASE
    )
    completion_ctx = re.compile(
        r'(?:target\s+completion\s+date|completion\s+date|scheduled\s+completion'
        r'|(?:baseline|planned|package|project)\s+completion|date\s+of\s+completion|end\s+date)'
        r'[\s:\-=]*([^\n]{5,40})',
        re.IGNORECASE
    )

    result: dict[str, Any] = {
        "duration_months": None,
        "duration_page": None,
        "duration_snippet": None,
        "commencement_date": None,
        "commencement_page": None,
        "target_completion_date": None,
        "completion_page": None,
    }

    for p in pages:
        txt = p.get("text", "")
        pn = p.get("page")

        if result["duration_months"] is None:
            m = duration_regex.search(txt)
            if m:
                qty = int(m.group(1))
                unit = m.group(2).lower()
                if "year" in unit:
                    qty *= 12
                elif "day" in unit:
                    qty = round(qty / 30.4, 1)
                result["duration_months"] = qty
                result["duration_page"] = pn
                result["duration_snippet"] = txt[max(0, m.start()-30): min(len(txt), m.end()+40)].strip()

        if result["commencement_date"] is None:
            m = commencement_ctx.search(txt)
            if m:
                date_str = _parse_date_from_text(m.group(1).strip())
                if date_str:
                    result["commencement_date"] = date_str
                    result["commencement_page"] = pn

        if result["target_completion_date"] is None:
            m = completion_ctx.search(txt)
            if m:
                date_str = _parse_date_from_text(m.group(1).strip())
                if date_str:
                    result["target_completion_date"] = date_str
                    result["completion_page"] = pn

        if result["commencement_date"] is None or result["target_completion_date"] is None:
            period = re.search(r'(?:implementation|project|package)\s+period[^\n:]*[:\s]+(.{0,30}?)\s+to\s+(.{0,30}?)(?:\.|\n|$)', txt, re.IGNORECASE)
            if period:
                start = _parse_date_from_text(period.group(1))
                end = _parse_date_from_text(period.group(2))
                if start and result["commencement_date"] is None:
                    result["commencement_date"] = start
                    result["commencement_page"] = pn
                if end and result["target_completion_date"] is None:
                    result["target_completion_date"] = end
                    result["completion_page"] = pn

    if result["duration_months"] is None and result["commencement_date"] and result["target_completion_date"]:
        start = datetime.date.fromisoformat(result["commencement_date"])
        end = datetime.date.fromisoformat(result["target_completion_date"])
        if end >= start:
            result["duration_months"] = round((end - start).days / 30.4375, 1)
            result["duration_page"] = result["commencement_page"]
            result["duration_snippet"] = "Derived from extracted commencement and completion dates."

    return result


def _parse_date_from_text(text: str) -> Optional[str]:
    """Extract and normalize a date string from freeform text. Returns ISO format or None."""
    # dd/mm/yyyy or dd-mm-yyyy
    m = re.search(r'\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})\b', text)
    if m:
        try:
            d = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return d.isoformat()
        except ValueError:
            pass
    # yyyy-mm-dd
    m = re.search(r'\b(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})\b', text)
    if m:
        try:
            d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return d.isoformat()
        except ValueError:
            pass
    # "1st April 2024" or "April 2024"
    months = {"jan":1,"feb":2,"mar":3,"apr":4,"may":5,"jun":6,
               "jul":7,"aug":8,"sep":9,"oct":10,"nov":11,"dec":12}
    m = re.search(r'\b(\d{1,2})[\-/](jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\-/](\d{4})\b', text, re.IGNORECASE)
    if m:
        try:
            return datetime.date(int(m.group(3)), months[m.group(2).lower()[:3]], int(m.group(1))).isoformat()
        except (ValueError, KeyError):
            pass
    m = re.search(
        r'\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{4})\b',
        text, re.IGNORECASE
    )
    if m:
        try:
            mo = months[m.group(2).lower()[:3]]
            d = datetime.date(int(m.group(3)), mo, int(m.group(1)))
            return d.isoformat()
        except (ValueError, KeyError):
            pass
    m = re.search(
        r'\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s\-]+(\d{4})\b',
        text, re.IGNORECASE
    )
    if m:
        try:
            mo = months[m.group(1).lower()[:3]]
            d = datetime.date(int(m.group(2)), mo, 1)
            return d.isoformat()
        except (ValueError, KeyError):
            pass
    return None


def _extract_project_identifiers(pages: list[dict]) -> dict[str, Any]:
    """Extract identity from exact labelled rows before using anchored text."""
    aliases = {
        "project_name": {"project", "project name", "name of project", "project title"},
        "project_id": {"project id", "project code"},
        "authority": {"implementing authority", "prepared for", "client authority", "implementing agency", "executing agency", "employer"},
        "contractor": {"contractor", "epc contractor", "main contractor", "concessionaire"},
        "location": {"project location", "location", "project district", "district"},
    }
    candidates: dict[str, list[dict[str, Any]]] = {key: [] for key in aliases}
    alternate_names: list[dict[str, Any]] = []
    alternate_locations: list[dict[str, Any]] = []

    def normalized(value: Any) -> str:
        return re.sub(r"\s+", " ", str(value or "").strip()).strip(" :-")

    def add(field: str, value: str, page: dict, snippet: str, priority: int = 0) -> None:
        value = normalized(value)[:250]
        if not value or any(item["value"].casefold() == value.casefold() for item in candidates[field]):
            return
        candidates[field].append({"value": value, "page": page.get("page"), "snippet": snippet[:350], "priority": priority, "extraction_method": _source_method(page)})

    for page in pages:
        for table in page.get("tables") or []:
            for row in getattr(table, "rows", None) or []:
                if len(row) < 2:
                    continue
                label = normalized(row[0]).lower()
                value = normalized(row[1])
                for field, field_aliases in aliases.items():
                    if label in field_aliases:
                        add(field, value, page, " | ".join(str(cell or "") for cell in row), priority=3)
                if "alternate" in label and ("project" in label or "reference" in label):
                    alternate_names.append({"value": value, "page": page.get("page"), "snippet": " | ".join(str(cell or "") for cell in row)})
                if "alternate" in label and ("district" in label or "location" in label):
                    alternate_locations.append({"value": value, "page": page.get("page"), "snippet": " | ".join(str(cell or "") for cell in row)})

        text = "\n".join(_normalize_doubled_line(line) for line in page.get("text", "").splitlines())
        line_patterns = {
            "project_name": r'^(?:project|project\s+name|name\s+of\s+(?:the\s+)?project|project\s+title)\s*[:\-=]\s*(.+)$',
            "project_id": r'^(?:project\s+id|project\s+code)\s*[:\-=]\s*(.+)$',
            "authority": r'^(?:implementing\s+authority|prepared\s+for|client\s+authority|implementing\s+agency|executing\s+agency|employer)\s*[:\-=]?\s+(.+)$',
            "contractor": r'^(?:epc\s+contractor|main\s+contractor|concessionaire|contractor)\s*[:\-=]?\s+(.+)$',
            "location": r'^(?:project\s+location|location|project\s+district)\s*[:\-=]\s*(.+)$',
        }
        for field, pattern in line_patterns.items():
            for match in re.finditer(pattern, text, re.IGNORECASE | re.MULTILINE):
                add(field, match.group(1), page, match.group(0), priority=2)

    values: dict[str, Any] = {}
    provenance: dict[str, Any] = {}
    for field, items in candidates.items():
        selected = max(items, key=lambda item: (item["priority"], -(item["page"] or 9999)), default=None)
        values[field] = selected["value"] if selected else None
        if selected:
            provenance[field] = {key: selected[key] for key in ("value", "page", "snippet", "extraction_method")}

    provenance["identity_candidates"] = {field: items for field, items in candidates.items() if items}
    provenance["alternate_project_names"] = alternate_names
    provenance["alternate_locations"] = alternate_locations
    return {**values, "provenance": provenance}


MILESTONE_CONTEXT_RE = re.compile(
    r"milestone|payment\s+schedule|schedule\s+of\s+payment|stage[\s\-]*wise"
    r"|progress\s+schedule|physical\s+progress\s+schedule",
    re.IGNORECASE,
)


def _weightage_column(headers: list[str], allow_bare_percent: bool = True) -> Optional[int]:
    """
    Index of the weightage column, or None.

    A bare "weight" is NOT enough. Engineering tables are full of weight
    columns — "Weight of pipe + fluid" on a hanger-spacing schedule matched the
    old substring test, and its rows were published as project milestones.
    A weightage column must say so: "weightage", "physical weight", or a weight
    column explicitly expressed as a percentage.

    `allow_bare_percent` covers the weaker signal of a column headed just
    "Percentage" or "(%)". Socio-economic survey tables ("Type of Occupation |
    Percentage") match that too, so the caller only enables it once the table
    has independent milestone evidence.
    """
    normalized = [re.sub(r"\s+", " ", (h or "").lower()).strip() for h in headers]

    for i, h in enumerate(normalized):
        if "weightage" in h or "physical" in h:
            return i
        if re.search(r"\bweights?\b", h) and "%" in h:
            return i
        if re.fullmatch(r"wt\.?\s*%?", h):
            return i

    if allow_bare_percent:
        for i, h in enumerate(normalized):
            if h in ("%", "pct", "percent", "percentage") or "(%)" in h:
                return i
    return None


def _amount_to_cr(raw: str, unit_hint: str = "") -> Optional[float]:
    """
    Convert an amount cell to crore, or None when the unit cannot be established.

    `unit_hint` is the column header (or the cell itself) and decides the unit
    whenever it names one. Failing that, digit grouping and magnitude can still
    prove the figure is in rupees. An unlabelled small number resolves to None
    rather than being assumed to be crore — see parse_inr.
    """
    money = parse_inr(raw, unit_hint=unit_hint)
    return money["value_cr"] if money else None


def _parse_milestone_table(
    table: Any,
    page_num: Optional[int],
    total_budget_cr: Optional[float],
    method: Optional[str],
    page_has_milestone_context: bool = False,
) -> list[dict]:
    """
    Parse a milestone / payment-schedule table into milestone records.

    Qualification requires POSITIVE evidence that this is a milestone schedule,
    because "has a percentage column" describes half the tables in a real DPR —
    occupational surveys, traffic counts, pavement design charts. One of:

      1. a milestone/stage column, or
      2. an explicit weightage column, or
      3. a bare percentage column, but only when the page talks about a
         milestone/payment schedule AND the table also carries a money column.

    Without this, a socio-economic survey ("Temple | 13 | 39.4%") and a pipe
    hanger schedule both parse as project milestones — which is what they did.
    """
    headers = [str(h or "").lower().strip() for h in (getattr(table, "headers", None) or [])]
    rows = getattr(table, "rows", None) or []
    if not headers or not rows:
        return []

    def _col(*aliases: str, skip: Optional[int] = None) -> Optional[int]:
        return next(
            (i for i, h in enumerate(headers) if i != skip and any(a in h for a in aliases)),
            None,
        )

    id_col = next((i for i, h in enumerate(headers) if h in {"id", "no", "no.", "sr", "sr.", "s.no", "serial"}), None)
    named_col = _col("milestone", "stage")
    is_named_milestone_table = named_col is not None
    if id_col is None and named_col is not None:
        id_col = named_col

    amt_col = _col("amount", "value", "financial", "cost", "payment")

    explicit_pct_col = _weightage_column(headers, allow_bare_percent=False)
    bare_pct_col = _weightage_column(headers, allow_bare_percent=True)
    start_col = _col("start", "commencement")
    end_col = _col("finish", "end", "completion", "target date")
    duration_col = _col("days", "duration")
    schedule_columns = start_col is not None and end_col is not None

    if is_named_milestone_table:
        pct_col = bare_pct_col
    elif explicit_pct_col is not None and (schedule_columns or page_has_milestone_context):
        pct_col = explicit_pct_col
    elif bare_pct_col is not None and page_has_milestone_context and amt_col is not None:
        pct_col = bare_pct_col
    else:
        return []

    if pct_col is None and amt_col is None:
        return []

    desc_col = named_col if named_col is not None and named_col != id_col else _col(
        "description", "particular", "activity", "work", "event", skip=id_col
    )

    out: list[dict] = []
    for row_idx, row in enumerate(rows):
        def cell(idx: Optional[int]) -> str:
            if idx is None or idx >= len(row):
                return ""
            return str(row[idx] or "").strip()

        pct: Optional[float] = None
        if pct_col is not None:
            pm = re.search(r"(\d{1,3}(?:\.\d+)?)", cell(pct_col))
            if pm:
                try:
                    parsed = float(pm.group(1))
                    pct = parsed if 0 < parsed <= 100 else None
                except ValueError:
                    pct = None

        val_cr = _amount_to_cr(cell(amt_col), headers[amt_col]) if amt_col is not None else None
        start_date = _parse_date_from_text(cell(start_col)) if start_col is not None else None
        end_date = _parse_date_from_text(cell(end_col)) if end_col is not None else None
        duration_days = None
        if duration_col is not None:
            duration_match = re.search(r"\d+(?:\.\d+)?", cell(duration_col))
            duration_days = float(duration_match.group(0)) if duration_match else None

        # Repeated header rows and spacer rows carry neither measure.
        if pct is None and val_cr is None:
            continue

        id_raw = cell(id_col)
        num_match = re.search(r"\d+", id_raw)
        m_num = num_match.group(0) if num_match else str(row_idx + 1)

        if total_budget_cr and pct and val_cr is None:
            val_cr = round(total_budget_cr * (pct / 100.0), 2)
        elif total_budget_cr and val_cr and pct is None:
            pct = round((val_cr / total_budget_cr) * 100.0, 1)

        out.append({
            "_num": m_num,
            "name": f"Milestone {m_num}",
            "description": (cell(desc_col) or id_raw or f"Milestone {m_num}")[:250],
            "physical_weightage_pct": pct,
            "financial_value_cr": val_cr,
            "start_date": start_date,
            "end_date": end_date,
            "target_date": end_date,
            "duration_days": duration_days,
            "source_page": page_num,
            "evidence_snippet": " | ".join(str(c or "") for c in row)[:300],
            "extraction_method": method,
        })

    return out


def _parse_milestone_pipe_row(line: str) -> tuple[Optional[str], Optional[float], Optional[float]]:
    """
    Parse a milestone row that reached us as pipe-joined text rather than as a
    NormalizedTable, e.g. "Milestone 1 | Site Mobilisation | 10% | 45.00".
    Returns (description, weightage_pct, financial_value_cr).
    """
    cells = [c.strip() for c in line.split("|")]
    if len(cells) < 2:
        return None, None, None

    desc: Optional[str] = None
    pct: Optional[float] = None
    val_cr: Optional[float] = None

    for c in cells[1:]:
        if not c:
            continue
        pm = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)\s*%", c)
        if pm:
            if pct is None:
                parsed = float(pm.group(1))
                pct = parsed if 0 < parsed <= 100 else None
            continue
        cm = re.fullmatch(r"(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(?:cr|crore)?", c, re.IGNORECASE)
        if cm:
            if val_cr is None:
                val_cr = _amount_to_cr(cm.group(1), c)
            continue
        if desc is None:
            desc = c

    return desc, pct, val_cr


def _extract_milestones(pages: list[dict], total_budget_cr: Optional[float]) -> list[dict]:
    """
    Extract milestones with correct percentage attribution.

    Percentages come from milestone-specific context only — a weightage column,
    a weightage keyword adjacent to the milestone line, or an inline "(X%)" —
    never from an arbitrary percentage somewhere in the description.

    Three sources are tried, most structured first:
      1. NormalizedTable milestone / payment-schedule tables
      2. pipe-joined table rows that reached us as page text
      3. narrative "Milestone N: ... Physical Weightage: X% - Rs. Y Cr" prose

    A milestone weightage stays NULL if no explicit weightage is found.
    """
    milestones: list[dict] = []
    seen_nums: set = set()

    def _add(record: dict) -> None:
        m_num = record.pop("_num")
        if m_num in seen_nums:
            return
        seen_nums.add(m_num)
        record["sequence_order"] = len(milestones) + 1
        milestones.append(record)

    # ── Source 1: structured milestone tables (authoritative) ─────────────────
    for p in pages:
        tables = p.get("tables") or []
        if not tables:
            continue
        # A bare "%" column only counts as weightage where the page itself is
        # talking about a milestone or payment schedule.
        page_has_milestone_context = bool(MILESTONE_CONTEXT_RE.search(p.get("text", "") or ""))
        for table in tables:
            for record in _parse_milestone_table(
                table,
                p.get("page"),
                total_budget_cr,
                _source_method(p, table=True),
                page_has_milestone_context=page_has_milestone_context,
            ):
                _add(record)

    # Pattern: "Milestone N: <description> (X%) - Rs. Y Cr"
    # The percentage must be on the SAME line or an explicit weightage line
    m_header = re.compile(
        r'^(?:milestone|stage)\s+(\d+)\s*[:\-–]?\s*(.{0,180})',
        re.IGNORECASE
    )

    # Weightage pattern: must be within 20 chars context of "weightage/weight/physical"
    # NOT just any percentage in the description
    weightage_ctx = re.compile(
        r'(?:physical\s+weightage|weightage|physical\s+weight|weight(?:age)?)'
        r'[\s:\-]*(\d{1,3}(?:\.\d+)?)\s*%',
        re.IGNORECASE
    )
    # Inline weightage: "(20%)" directly at end of milestone header line
    inline_pct = re.compile(r'\((\d{1,3}(?:\.\d+)?)\s*%\)\s*$')

    # Financial value on the same line
    cr_pattern = re.compile(
        r'(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(?:cr|crore)\b',
        re.IGNORECASE
    )

    # ── Sources 2 & 3: line scan over page text ───────────────────────────────
    for p in pages:
        txt = p.get("text", "")
        pn = p.get("page")
        lines = txt.split("\n")

        for line_idx, line in enumerate(lines):
            line_s = line.strip().lstrip("-•* \t")
            m = m_header.match(line_s)
            if not m:
                continue

            m_num = m.group(1).strip()
            if m_num in seen_nums:
                continue

            full_desc = m.group(2).strip()

            # Get 3-line lookahead for weightage context
            lookahead = " ".join(lines[line_idx: min(line_idx + 4, len(lines))])

            # A pipe-joined table row carries its own cells — parse them from
            # this line alone, never from the lookahead (which spans siblings).
            pipe_desc = pipe_pct = pipe_val = None
            if "|" in line_s:
                pipe_desc, pipe_pct, pipe_val = _parse_milestone_pipe_row(line_s)

            # 1. Try explicit weightage keyword
            pct: Optional[float] = None
            wm = weightage_ctx.search(lookahead)
            if wm:
                try:
                    pct = float(wm.group(1))
                except ValueError:
                    pass

            # 2. Try inline parenthetical percentage AT END of header line only
            if pct is None:
                im = inline_pct.search(full_desc)
                if im:
                    try:
                        pct = float(im.group(1))
                        # Remove the "(X%)" from description
                        full_desc = full_desc[:im.start()].strip()
                    except ValueError:
                        pass

            # 3. Percentage cell of a pipe-joined table row
            if pct is None:
                pct = pipe_pct

            # 4. NO fallback to generic percentage in description — leave null
            val_cr: Optional[float] = pipe_val
            if val_cr is None:
                cm = cr_pattern.search(lookahead)
                if cm:
                    try:
                        val_cr = float(cm.group(1).replace(",", ""))
                    except ValueError:
                        pass

            # Derive missing from known
            if total_budget_cr and pct and pct > 0 and not val_cr:
                val_cr = round(total_budget_cr * (pct / 100.0), 2)
            elif total_budget_cr and val_cr and val_cr > 0 and pct is None:
                pct = round((val_cr / total_budget_cr) * 100.0, 1)

            # Clean description
            if pipe_desc:
                clean_desc = pipe_desc
            else:
                clean_desc = re.sub(r'\(\s*\d+%\s*\)', '', full_desc)
                clean_desc = re.sub(
                    r'[\-:]\s*(?:rs\.?|inr|₹)?\s*[\d,]+(?:\.\d+)?\s*(?:cr|crore)\b',
                    '', clean_desc, flags=re.I
                ).strip()

            # Snippet for provenance
            snippet_start = max(0, line_idx - 0)
            snippet = "\n".join(lines[snippet_start: min(line_idx + 3, len(lines))])[:300]

            _add({
                "_num": m_num,
                "name": f"Milestone {m_num}",
                "description": (clean_desc[:250] or f"Milestone {m_num}"),
                "physical_weightage_pct": pct,       # null if not reliably found
                "financial_value_cr": val_cr,
                "source_page": pn,
                "evidence_snippet": snippet,
                "extraction_method": _source_method(p),
            })

    return milestones


BOQ_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "item": ("item no", "item", "sl no", "sl.", "s. no", "s.no", "sr no", "sr.", "serial", "code"),
    "description": ("description", "particular", "work item", "item of work", "nomenclature", "component"),
    "quantity": ("quantity", "qty", "quantum", "approx. quantity", "approx quantity", "nos."),
    "unit": ("unit", "uom", "u.o.m"),
    "rate": ("rate", "unit rate", "rate in", "rate ("),
    "amount": ("amount", "total cost", "total amount", "cost in", "value", "total"),
}


def _is_descriptive(text: str) -> bool:
    """
    True when a cell names something rather than just carrying digits.
    A BOQ line item describes a work item; "3" does not.
    """
    value = str(text or "").strip()
    letters = sum(1 for ch in value if ch.isalpha())
    return letters >= 3


def _numeric_cell(raw: str) -> Optional[float]:
    """Numeric value of a table cell, or None when it is not a plain number."""
    text = str(raw or "").strip()
    if not text:
        return None
    if not re.fullmatch(r"[\s₹rRsS.,()\-\d]+", text):
        return None
    cleaned = re.sub(r"[^\d.\-]", "", text)
    if not cleaned or cleaned in ("-", ".", "-."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _flatten_header_cell(cell: Any) -> str:
    """'Rate In\\n(Rs.)' → 'rate in (rs.)'. Multi-line headers are the norm."""
    return re.sub(r"\s+", " ", str(cell or "").replace("\n", " ")).strip().lower()


def _header_alias_score(cells: list[str]) -> int:
    return sum(
        1 for aliases in BOQ_COLUMN_ALIASES.values()
        if any(any(alias in c for alias in aliases) for c in cells)
    )


def _resolve_boq_header(table: Any) -> tuple[list[str], list[list[str]]]:
    """
    Find the real header row and return (headers, data_rows).

    Row 0 was previously assumed to be the header. Real BOQ tables open with a
    merged title ("BILL OF QUANTITIES — PACKAGE II"), a blank spacer, or a
    two-line header, so that assumption silently produced a header of junk and
    the column aliases never matched anything.
    """
    raw_headers = [_flatten_header_cell(h) for h in (getattr(table, "headers", None) or [])]
    raw_rows = [[str(c or "") for c in row] for row in (getattr(table, "rows", None) or [])]

    candidates: list[tuple[int, list[str], list[list[str]]]] = []
    if raw_headers:
        candidates.append((_header_alias_score(raw_headers), raw_headers, raw_rows))

    # Try the first two data rows as the header instead.
    for idx in range(min(2, len(raw_rows))):
        cells = [_flatten_header_cell(c) for c in raw_rows[idx]]
        candidates.append((_header_alias_score(cells), cells, raw_rows[idx + 1:]))

    # A two-line header: join row 0 of the data with the declared header.
    if raw_headers and raw_rows:
        merged = [
            _flatten_header_cell(f"{h} {c}")
            for h, c in zip(raw_headers, list(raw_rows[0]) + [""] * len(raw_headers))
        ]
        candidates.append((_header_alias_score(merged), merged, raw_rows[1:]))

    score, headers, rows = max(candidates, key=lambda c: c[0], default=(0, [], []))
    return headers, rows


_MONEY_HEADER_RE = re.compile(r"rate|amount|cost|price|rs\.?|₹|inr|value|lakh|crore", re.IGNORECASE)


def _boq_columns(
    headers: list[str], rows: list[list[str]], allow_content_inference: bool = True
) -> tuple[Optional[dict[str, Optional[int]]], str]:
    """
    Map BOQ roles onto column indices.

    First by header alias. Failing that, by content: among the columns that are
    predominantly numeric, find the (quantity, rate, amount) triple that
    actually satisfies qty × rate = amount on most rows. Dpr3 carries 160 tables
    and not one of them names a quantity column, so header matching alone can
    never read its schedules.
    """
    columns: dict[str, Optional[int]] = {
        name: next(
            (i for i, header in enumerate(headers) if any(alias in header for alias in aliases)),
            None,
        )
        for name, aliases in BOQ_COLUMN_ALIASES.items()
    }
    if all(columns[k] is not None for k in ("quantity", "rate", "amount")):
        return columns, "header_alias"

    # "Three numeric columns where a × b = c" also describes a ventilation
    # schedule (285 CFM × 10 air changes = 2850). Content inference is only
    # allowed once something says this table is about money.
    if not allow_content_inference:
        return None, "none"

    if not rows:
        return None, "none"

    width = max((len(r) for r in rows), default=0)
    if width < 3:
        return None, "none"

    numeric: dict[int, list[Optional[float]]] = {}
    for col in range(width):
        values = [_numeric_cell(r[col]) if col < len(r) else None for r in rows]
        if sum(1 for v in values if v is not None and v > 0) >= max(2, int(0.5 * len(rows))):
            numeric[col] = values

    if len(numeric) < 3:
        return None, "none"

    best: Optional[tuple[float, int, int, int]] = None
    for q_col, q_vals in numeric.items():
        for r_col, r_vals in numeric.items():
            if r_col == q_col:
                continue
            for a_col, a_vals in numeric.items():
                if a_col in (q_col, r_col):
                    continue
                checked = agreed = 0
                for q, r, a in zip(q_vals, r_vals, a_vals):
                    if q is None or r is None or a is None or a <= 0:
                        continue
                    checked += 1
                    if abs(q * r - a) <= max(0.05 * a, 1.0):
                        agreed += 1
                if checked >= 2:
                    ratio = agreed / checked
                    if ratio >= 0.6 and (best is None or ratio > best[0]):
                        best = (ratio, q_col, r_col, a_col)

    if best is None:
        return None, "none"

    _ratio, q_col, r_col, a_col = best

    # The inferred "amount" column has to look like money. A land-acquisition
    # schedule ("Vairiguri | 0.608 | 1.280 | 0.650 | 0.050") also contains a
    # numeric triple that multiplies out, but those are hectares. Either the
    # column says it holds money, or its magnitudes have to be rupee-sized.
    amount_header = headers[a_col] if a_col < len(headers) else ""
    amount_values = [v for v in numeric[a_col] if v is not None and v > 0]
    header_says_money = bool(_MONEY_HEADER_RE.search(amount_header))
    magnitude_says_money = bool(amount_values) and statistics.median(amount_values) >= 1000.0
    if not (header_says_money or magnitude_says_money):
        return None, "none"

    # A bill of QUANTITIES measures work in units — cum, sqm, rm, nos, MT.
    # A land-acquisition schedule (village | chainage | area | rate | cost) is a
    # priced table with no unit of measurement, and it is not a BOQ: counting it
    # as one produced a reconciliation FAIL against the sanctioned budget and a
    # defect score for a document that had done nothing wrong.
    if columns.get("unit") is None:
        return None, "none"
    text_cols = [c for c in range(width) if c not in numeric]
    columns["quantity"], columns["rate"], columns["amount"] = q_col, r_col, a_col
    if columns["description"] is None:
        # The widest non-numeric column is the description.
        columns["description"] = max(
            text_cols,
            key=lambda c: sum(len(r[c]) for r in rows if c < len(r)),
            default=None,
        )
    if columns["description"] is None:
        return None, "none"
    return columns, "inferred_from_content"


def _extract_boq_items(pages: list[dict]) -> tuple[list[dict], str]:
    """
    Extract BOQ line items.

    Returns (items, completeness_status) where completeness_status is one of:
      COMPLETE / PARTIAL / NO_BOQ / UNREADABLE_BOQ

    The pipe-delimited approach is the primary method (from pdfplumber table extraction).
    A fallback pattern handles space/tab-separated rows.
    """
    boq: list[dict] = []
    incomplete_boq_rows = False

    # Primary: strict pipe-delimited (produced by pdfplumber table joins)
    boq_pipe_regex = re.compile(
        r'(\d+[\.\d]*)\s*\|\s*([^|]+)\s*\|\s*([\d,]+(?:\.\d+)?)\s*\|\s*([a-zA-Z0-9_\/.]+)\s*\|\s*([\d,]+(?:\.\d+)?)\s*\|\s*([\d,]+(?:\.\d+)?)'
    )

    # Secondary: tab/space-aligned BOQ rows
    # Item# [spaces] Description [spaces] Qty Unit Rate Amount
    boq_space_regex = re.compile(
        r'^(\d+[\.\d]*)\s{2,}(.{5,40})\s{2,}([\d,]+(?:\.\d+)?)\s+((?:cum|sqm|rm|kg|nos?|ls?|each|set|mt)\b)'
        r'\s+([\d,]+(?:\.\d+)?)\s+([\d,]+(?:\.\d+)?)',
        re.IGNORECASE | re.MULTILINE
    )

    # A page naming the schedule tells us a BOQ EXISTS. It does not tell us the
    # BOQ is on that page — in a real DPR the narrative references it chapters
    # away from the annexure that holds it. The old code searched only these
    # pages and so never saw the one parseable rate schedule in a 716-page DPR.
    # Keyword pages now decide completeness semantics only; every table on every
    # page is examined and judged on its own shape.
    boq_section_seen = any(
        kw in p.get("text", "").lower()
        for p in pages
        for kw in ("bill of quantities", "boq", "schedule of quantities", "schedule of rates")
    )
    boq_page_found = boq_section_seen

    for p in pages:
        txt = p.get("text", "")
        pn = p.get("page")
        page_is_boq_context = any(
            kw in txt.lower()
            for kw in ("bill of quantities", "boq", "schedule of quantities", "schedule of rates")
        )
        items_before_tables = len(boq)

        # Prefer normalized table cells over reconstructed text when available.
        for table in p.get("tables", []):
            headers, rows = _resolve_boq_header(table)
            if not headers or not rows:
                continue

            has_money_signal = page_is_boq_context or any(_MONEY_HEADER_RE.search(h) for h in headers)
            columns, column_basis = _boq_columns(
                headers, rows, allow_content_inference=has_money_signal
            )
            if columns is None:
                continue

            parsed_rows: list[dict] = []
            arithmetic_ok = 0
            arithmetic_checked = 0

            for row in rows:
                def cell(name: str) -> str:
                    index = columns.get(name)
                    if index is None or index >= len(row):
                        return ""
                    return re.sub(r"\s+", " ", str(row[index] or "")).strip()

                qty = _numeric_cell(cell("quantity"))
                rate = _numeric_cell(cell("rate"))
                amount = _numeric_cell(cell("amount"))
                description = cell("description")

                if qty is None or rate is None or amount is None:
                    if page_is_boq_context and qty is None and rate and amount and _is_descriptive(description):
                        amount_header = headers[columns["amount"]] if columns.get("amount") is not None else ""
                        money = parse_inr(cell("amount"), unit_hint=amount_header)
                        parsed_rows.append({
                            "item_id": cell("item") or str(len(boq) + len(parsed_rows) + 1),
                            "description": description[:150],
                            "quantity": None,
                            "unit": cell("unit"),
                            "rate": rate,
                            "amount": amount,
                            "amount_cr": money["value_cr"] if money else None,
                            "amount_unit": money["unit"] if money else MoneyUnit.UNKNOWN,
                            "amount_unit_basis": money["basis"] if money else None,
                            "source_page": pn,
                            "evidence_snippet": " | ".join(str(c or "") for c in row)[:300],
                            "extraction_method": "table",
                            "column_basis": column_basis,
                            "incomplete": True,
                        })
                        incomplete_boq_rows = True
                    continue
                if qty <= 0 or rate <= 0 or amount <= 0:
                    continue
                # A description that is itself a number is a spilled column, and
                # a row repeating the header is a page-break artefact.
                if not _is_descriptive(description):
                    continue
                if description.lower() in headers:
                    continue

                arithmetic_checked += 1
                if abs(qty * rate - amount) <= max(0.05 * amount, 1.0):
                    arithmetic_ok += 1

                amount_header = headers[columns["amount"]] if columns.get("amount") is not None else ""
                money = parse_inr(cell("amount"), unit_hint=amount_header)
                parsed_rows.append({
                    "item_id": cell("item") or str(len(boq) + len(parsed_rows) + 1),
                    "description": description[:150],
                    "quantity": qty,
                    "unit": cell("unit"),
                    "rate": rate,
                    "amount": amount,
                    # The header names the currency unit ("Amount (Rs Lakh)"),
                    # so record an authoritative crore value while we still
                    # have it — the aggregate check would otherwise have to
                    # guess the unit from magnitude alone.
                    "amount_cr": money["value_cr"] if money else None,
                    "amount_unit": money["unit"] if money else MoneyUnit.UNKNOWN,
                    "amount_unit_basis": money["basis"] if money else None,
                    "source_page": pn,
                    "evidence_snippet": " | ".join(str(c or "") for c in row)[:300],
                    "extraction_method": "table",
                    "column_basis": column_basis,
                })

            if not parsed_rows:
                continue

            # Columns named by an explicit header are trusted as declared.
            # Columns inferred from cell content have to prove themselves:
            # qty × rate must reconcile on most rows, or this is a survey table
            # with three numeric columns rather than a rate schedule.
            if column_basis == "inferred_from_content":
                if arithmetic_checked == 0 or (arithmetic_ok / arithmetic_checked) < 0.6:
                    continue

            boq.extend(parsed_rows)
            boq_page_found = True

        # The page text already contains the pipe-joined rendering of every
        # table on this page, so running the text regexes after a successful
        # structured pass would re-match the same rows — with different item ids
        # and descriptions, defeating dedup and inflating the BOQ total.
        if len(boq) > items_before_tables:
            continue

        # Pipe-delimited rows
        pipe_items_before = len(boq)
        for m in boq_pipe_regex.finditer(txt):
            try:
                qty = float(m.group(3).replace(",", ""))
                rate = float(m.group(5).replace(",", ""))
                amount = float(m.group(6).replace(",", ""))
                # Text-derived rows are now scanned across the whole document
                # rather than a keyword-filtered subset, so they must earn their
                # place: either the page announces a schedule, or the row's own
                # arithmetic reconciles.
                # A text-derived row has to reconcile. The only relaxation is
                # on a page that announces a schedule, and even there the amount
                # must be a real sum of money — an emission-factor row
                # ("Bharat Stage-VI | 1 | 0.10 | 0.06 | 0.0045") is neither.
                # Relative tolerance only. An absolute floor made every
                # tiny-number row (emission factors, ratios) reconcile by
                # default: "Bharat Stage-VI | 1 | 0.10 | 0.06 | 0.0045".
                if abs(qty * rate - amount) > 0.05 * amount and not (
                    page_is_boq_context and amount >= 1000.0
                ):
                    continue
                # "4 | 3 | 2 | 6 | 5 | 10" is a grid of numbers, not a priced
                # item of work. A BOQ line names what is being built.
                if not _is_descriptive(m.group(2)):
                    continue
                # A row of zeros satisfies qty x rate = amount trivially — that
                # is a traffic-count row ("3 Axle truck | 0.000 | 0 | 0.000"),
                # not a priced item.
                if qty <= 0 or rate <= 0 or amount <= 0:
                    continue
                boq_page_found = True
                boq.append({
                    "item_id": m.group(1).strip(),
                    "description": m.group(2).strip()[:150],
                    "quantity": qty,
                    "unit": m.group(4).strip(),
                    "rate": rate,
                    "amount": amount,
                    "source_page": pn,
                    "evidence_snippet": m.group(0)[:300],
                    "extraction_method": _source_method(p),
                })
            except ValueError:
                pass

        # Space/tab-aligned rows (only if the pipe pass found nothing on THIS
        # page — a global check would disable this path for every later page as
        # soon as any one page matched the pipe format).
        if len(boq) == pipe_items_before:
            for m in boq_space_regex.finditer(txt):
                try:
                    qty = float(m.group(3).replace(",", ""))
                    rate = float(m.group(5).replace(",", ""))
                    amount = float(m.group(6).replace(",", ""))
                    if abs(qty * rate - amount) > 0.05 * amount and not (
                        page_is_boq_context and amount >= 1000.0
                    ):
                        continue
                    if not _is_descriptive(m.group(2)):
                        continue
                    if qty <= 0 or rate <= 0 or amount <= 0:
                        continue
                    boq_page_found = True
                    boq.append({
                        "item_id": m.group(1).strip(),
                        "description": m.group(2).strip()[:150],
                        "quantity": qty,
                        "unit": m.group(4).strip(),
                        "rate": rate,
                        "amount": amount,
                        "source_page": pn,
                        "evidence_snippet": m.group(0)[:300],
                        "extraction_method": _source_method(p),
                    })
                except ValueError:
                    pass

    unique: list[dict] = []
    seen = set()
    for item in boq:
        key = (item.get("source_page"), item.get("item_id"), item.get("description"), item.get("amount"))
        if key not in seen:
            seen.add(key)
            unique.append(item)
    boq = unique

    # Determine completeness.
    #
    # NO_BOQ is a claim that the document HAS no bill of quantities. It must not
    # be used for "there is one and we failed to read it" — the previous code
    # only ever set boq_page_found on a successful parse, making UNREADABLE_BOQ
    # unreachable and reporting NO_BOQ about a DPR that names its BOQ on 28
    # pages. That difference decides whether the authority chases a contractor
    # or chases a scanner.
    if boq:
        completeness = "PARTIAL" if len(boq) < 3 or incomplete_boq_rows else "COMPLETE"
    elif boq_section_seen:
        completeness = "UNREADABLE_BOQ"
    else:
        completeness = "NO_BOQ"

    return boq, completeness


# Physically possible ranges. A regex match outside its field's range is not a
# reading of that field — it is the regex landing on some other number. Without
# this, "bridges with additional two lane: 5 Nos." was published as lanes=5 and
# a road DPR acquired a built-up area, each carrying a confident page citation.
FACT_PLAUSIBLE_RANGES: dict[str, tuple[float, float]] = {
    "carriageway_width_m": (3.0, 40.0),
    "lanes": (1, 12),
    "road_width_m": (3.0, 100.0),
    "lane_width_m": (2.5, 5.5),
    "design_speed_kmph": (20, 160),
    "project_length_km": (0.05, 2000.0),
    "design_life_years": (5, 120),
    "pavement_thickness_mm": (50, 1500),
    "shoulder_width_m": (0.5, 10.0),
    "cbr_pct": (1.0, 30.0),
    "msa": (0.1, 500.0),
    "superelevation_pct": (1.0, 10.0),
    "vertical_clearance_m": (2.0, 20.0),
    "building_height_m": (2.0, 400.0),
    "floor_count": (1, 150),
    "far": (0.1, 20.0),
    "plot_area_sqm": (10.0, 10_000_000.0),
    "built_up_area_sqm": (10.0, 10_000_000.0),
    "setback_front_m": (0.5, 50.0),
    "setback_rear_m": (0.5, 50.0),
    "setback_side_m": (0.5, 50.0),
    "staircase_width_m": (0.75, 10.0),
    "corridor_width_m": (0.75, 15.0),
    "bridge_span_m": (2.0, 3000.0),
    "girder_depth_m": (0.2, 15.0),
    "min_sewer_diameter_mm": (75, 4000),
    "peak_discharge_lps": (0.1, 100000.0),
    "basic_wind_speed_mps": (20.0, 80.0),
    "seismic_zone_factor": (0.01, 0.5),
    "importance_factor": (1.0, 2.0),
    "response_reduction_factor": (1.0, 6.0),
    "reinforcement_grade_mpa": (200.0, 700.0),
    "site_altitude_m": (0.0, 6000.0),
    "staircase_count": (1, 60),
    "lift_well_count": (1, 60),
}

# Fields that only mean something for a given kind of project. A road DPR has
# no floor-area ratio; matching one means the regex found somebody else's number.
FACT_PROJECT_TYPES: dict[str, tuple[str, ...]] = {
    "carriageway_width_m": ("road",), "lanes": ("road",), "road_width_m": ("road",),
    "lane_width_m": ("road",), "design_speed_kmph": ("road",), "pavement_thickness_mm": ("road",),
    "shoulder_width_m": ("road",), "pavement_design": ("road",), "cbr_pct": ("road",),
    "msa": ("road",), "superelevation_pct": ("road",),
    "building_height_m": ("building",), "floor_count": ("building",), "far": ("building",),
    "plot_area_sqm": ("building",), "built_up_area_sqm": ("building",),
    "setback_front_m": ("building",), "setback_rear_m": ("building",), "setback_side_m": ("building",),
    "staircase_width_m": ("building",), "corridor_width_m": ("building",),
    "staircase_count": ("building",), "lift_well_count": ("building",),
    "bridge_span_m": ("bridge",), "girder_depth_m": ("bridge",),
    "min_sewer_diameter_mm": ("drainage",), "peak_discharge_lps": ("drainage",),
}

# Sentence fragments that are grammar, not specifications.
_TEXT_FACT_REJECT_PREFIX = re.compile(
    r"^(?:has|have|had|is|are|was|were|been|being|shall|will|would|should|may|can"
    r"|do|does|did|the\s+same|as\s+per|@|and|or|of|to|for|in|on|with)\b",
    re.IGNORECASE,
)
# "M30 concrete ... or as per drawings" still states M30 — only reject a value
# that is nothing but a deferral.
_TEXT_FACT_REJECT_CONTAINS = re.compile(
    r"whichever|shall\s+be\s+as\s+(?:per|directed)|see\s+(?:table|clause)|\.{3,}|_{3,}",
    re.IGNORECASE,
)
# "4.70 – 9.00m" is a range, not a value.
_VALUE_RANGE_RE = re.compile(r"^\s*[–\-—to]{1,2}\s*(\d+(?:\.\d+)?)", re.IGNORECASE)


def _fact_applies_to(field: str, project_type: Optional[str]) -> bool:
    if not project_type:
        return True
    allowed = FACT_PROJECT_TYPES.get(field)
    return True if allowed is None else project_type.lower() in allowed


def _fact_in_range(field: str, value: Any) -> bool:
    bounds = FACT_PLAUSIBLE_RANGES.get(field)
    if bounds is None or not isinstance(value, (int, float)):
        return True
    return bounds[0] <= float(value) <= bounds[1]


def _extract_technical_facts(
    pages: list[dict],
    project_type: Optional[str] = None,
    source_override: Optional[str] = None,
) -> dict[str, Any]:
    """
    Extract technical parameters across Road, Bridge, Building, and Drainage domains.
    Each extracted fact retains page provenance: {field: {"value": v, "page": n, "snippet": s}}.

    A candidate is only accepted if it is plausible for its field and relevant
    to `project_type` (None = extract everything, used by multi-sector tests).
    Where a second, materially different value for the same field appears
    elsewhere, the fact is marked ambiguous and carries the alternative rather
    than silently presenting the first match as settled fact.

    `source_override` stamps the extraction_method — used by the diagram-OCR
    pass so text recovered from a drawing is never mistaken for body text.
    """
    facts: dict[str, Any] = {}

    def _record_alternative(field: str, value: Any, page: Any, snippet: str) -> None:
        existing = facts.get(field)
        if not existing or existing.get("value") == value:
            return
        try:
            base = abs(float(existing["value"]))
            differs = abs(float(value) - float(existing["value"])) > max(0.2 * base, 1e-9)
        except (TypeError, ValueError):
            differs = str(value) != str(existing["value"])
        if not differs:
            return
        alternatives = existing.setdefault("alternatives", [])
        if len(alternatives) < 3 and all(a["value"] != value for a in alternatives):
            alternatives.append({"value": value, "page": page, "snippet": snippet})
            existing["ambiguous"] = True

    def _find_fact(pages, patterns: list[str], field: str, converter=float, unit_expected=""):
        if not _fact_applies_to(field, project_type):
            return
        for pattern in patterns:
            regex = re.compile(pattern, re.IGNORECASE)
            for p in pages:
                txt = p.get("text", "")
                for m in regex.finditer(txt):
                    matched_val = next((g for g in m.groups() if g is not None), None)
                    if matched_val is None:
                        continue
                    try:
                        val = converter(matched_val.replace(",", ""))
                    except (ValueError, IndexError):
                        continue
                    if not _fact_in_range(field, val):
                        continue

                    snippet = txt[max(0, m.start() - 30): min(len(txt), m.end() + 40)].strip()
                    if field in facts:
                        _record_alternative(field, val, p.get("page"), snippet)
                        continue

                    record = {
                        "value": val,
                        "page": p.get("page"),
                        "snippet": snippet,
                        "unit": unit_expected,
                        "extraction_method": source_override or _source_method(p),
                    }
                    # "Total Formation Width: 4.70 – 9.00m" states a range. Keep
                    # the low value but say so, instead of reporting 4.70 as the
                    # formation width.
                    tail = txt[m.end(): m.end() + 24]
                    range_match = _VALUE_RANGE_RE.match(tail)
                    if range_match:
                        try:
                            upper = float(range_match.group(1))
                            if upper > val:
                                record["value_range"] = [val, upper]
                                record["ambiguous"] = True
                        except ValueError:
                            pass
                    facts[field] = record

    def _find_text_fact(patterns: list[str], field: str, vocabulary: tuple[str, ...] = ()):
        if not _fact_applies_to(field, project_type):
            return
        for pattern in patterns:
            regex = re.compile(pattern, re.IGNORECASE)
            for page in pages:
                text = page.get("text", "")
                for match in regex.finditer(text):
                    value = next((group for group in match.groups() if group), match.group(0)).strip()
                    value = re.sub(r"\s+", " ", value)
                    if "....." in value or len(value) < 2:
                        continue
                    if _TEXT_FACT_REJECT_PREFIX.match(value) or _TEXT_FACT_REJECT_CONTAINS.search(value):
                        continue
                    if vocabulary and not any(term in value.lower() for term in vocabulary):
                        continue
                    if field in facts:
                        continue
                    facts[field] = {
                        "value": value[:200],
                        "page": page.get("page"),
                        "snippet": text[max(0, match.start() - 30):match.end() + 40].strip(),
                        "unit": "",
                        "extraction_method": source_override or _source_method(page),
                    }
                    return

    # ── 1. Highway & Road Parameters ──────────────────────────────────────────
    _find_fact(pages, [
        # The unit is mandatory: "Carriageway: 3.70 - Road Cross Sections: 6.00m"
        # was otherwise read as a 3.7 m carriageway.
        r'(?:carriageway\s+width|width\s+of\s+carriageway|carriageway)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m\b|meter|metre)',
        r'(\d+(?:\.\d+)?)\s*m\s*(?:wide\s+)?carriageway',
    ], "carriageway_width_m", float, "m")

    _find_fact(pages, [
        # A bare "lane:" matched "bridges with additional two lane: 5 Nos."
        # and published 5 bridges as 5 lanes.
        r'(?:number\s+of\s+lanes|no\.?\s+of\s+lanes|lane\s+configuration)[\s:\-=]+(\d+)',
        r'(\d+)\s*[-–]?\s*lane\b',
    ], "lanes", int, "lanes")

    _find_fact(pages, [
        r'(?:road\s+width|formation\s+width|right\s+of\s+way|row)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "road_width_m", float, "m")

    _find_fact(pages, [
        r'(?:lane\s+width|width\s+of\s+lane)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "lane_width_m", float, "m")

    _find_fact(pages, [
        r'(?:design\s+speed|speed\s+limit)[\s:\-=]+(\d+)\s*(?:kmph|km/h|km)',
    ], "design_speed_kmph", int, "kmph")

    _find_fact(pages, [
        r'(?:total\s+(?:project\s+)?length|project\s+length|corridor\s+length)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:km|kms)',
    ], "project_length_km", float, "km")

    _find_fact(pages, [
        r'(?:design\s+(?:period|life)|service\s+life)[\s:\-=]+(\d+)\s*years?',
    ], "design_life_years", int, "years")

    _find_fact(pages, [
        r'(?:pavement\s+thickness|crust\s+thickness|total\s+crust)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:mm)?',
    ], "pavement_thickness_mm", float, "mm")
    _find_fact(pages, [r'(?:paved\s+shoulder\s+width|shoulder\s+width)[\s:\-=]+(\d+(?:\.\d+)?)\s*m'], "shoulder_width_m", float, "m")
    _find_text_fact([r'(?:pavement\s+(?:type|design)|type\s+of\s+pavement)[\s:\-=]+([^\n\r]+)'], "pavement_design")
    _find_fact(pages, [r'(?:design\s+)?cbr[\s:\-=]+(\d+(?:\.\d+)?)\s*%?'], "cbr_pct", float, "%")
    _find_fact(pages, [r'(?:design\s+traffic|traffic\s+loading)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:msa|million\s+standard\s+axles)'], "msa", float, "MSA")
    _find_fact(pages, [r'(?:maximum\s+)?superelevation[\s:\-=]+(\d+(?:\.\d+)?)\s*%?'], "superelevation_pct", float, "%")
    _find_fact(pages, [r'(?:vertical\s+clearance|clear\s+height)[\s:\-=]+(\d+(?:\.\d+)?)\s*m'], "vertical_clearance_m", float, "m")

    # ── 2. Building & Civil Infrastructure Parameters ─────────────────────────
    _find_fact(pages, [
        r'(?:staircase\s+width|stair\s+width|width\s+of\s+staircase|flight\s+width)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "staircase_width_m", float, "m")

    _find_fact(pages, [
        r'(?:building\s+height|total\s+height|height\s+of\s+building|structure\s+height)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "building_height_m", float, "m")

    _find_fact(pages, [
        r'(?:floor\s+count|number\s+of\s+floors|storeys?|stories)[\s:\-=]+(\d+)',
        r'(?:g\s*\+\s*(\d+))\s*(?:floors?|storeys?)',
    ], "floor_count", int, "floors")

    _find_fact(pages, [
        r'(?:front\s+setback|front\s+margin|setback\s+front)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "setback_front_m", float, "m")

    _find_fact(pages, [
        r'(?:rear\s+setback|rear\s+margin|setback\s+rear)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "setback_rear_m", float, "m")

    _find_fact(pages, [
        r'(?:side\s+setback|side\s+margin|setback\s+side)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "setback_side_m", float, "m")

    _find_fact(pages, [
        r'(?:floor\s+area\s+ratio(?:\s*\([a-z0-9_\-]+\))?|floor\s+space\s+index(?:\s*\([a-z0-9_\-]+\))?|\bfar\b|\bfsi\b)[\s:\-=]+(\d+(?:\.\d+)?)',
    ], "far", float, "")

    _find_fact(pages, [
        r'(?:plot\s+area|site\s+area|total\s+site\s+area)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:sq\.?\s*m|sqm|m2)?',
    ], "plot_area_sqm", float, "sqm")

    _find_fact(pages, [
        r'(?:built\s+up\s+area|total\s+built\s+up|gross\s+built\s+up)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:sq\.?\s*m|sqm|m2)?',
    ], "built_up_area_sqm", float, "sqm")

    _find_fact(pages, [
        r'(?:corridor\s+width|passageway\s+width|passage\s+width)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "corridor_width_m", float, "m")
    _find_text_fact([r'(?:occupancy\s+(?:type|classification)|building\s+occupancy)[\s:\-=]+([^\n\r]+)'], "occupancy")
    _find_text_fact([r'(?:structure\s+type|structural\s+system)[\s:\-=]+([^\n\r]+)', r'(RCC\s+framed\s+structure[^\n\r]*)'], "structure_type")
    _find_fact(pages, [r'(?:basic\s+wind\s+speed)[^\d]{0,20}(\d+(?:\.\d+)?)\s*m/sec'], "basic_wind_speed_mps", float, "m/s")
    _find_fact(pages, [r'(?:seismic\s+zone\s+factor)[^\d]{0,20}(\d+(?:\.\d+)?)'], "seismic_zone_factor", float, "")
    _find_fact(pages, [r'(?:importance\s+factor)[^\d]{0,20}(\d+(?:\.\d+)?)'], "importance_factor", float, "")
    _find_text_fact(
        [r'(?:soil\s+type)[\s:=]+([^\n\r]+)'], "soil_type",
        vocabulary=("hard", "soft", "medium", "rock", "clay", "sand", "silt", "loam",
                    "cotton", "gravel", "murum", "alluvial", "laterite",
                    "type i", "type ii", "type iii"),
    )
    _find_fact(pages, [r'(?:response\s+reduction\s+factor)[^\d]{0,20}(\d+(?:\.\d+)?)'], "response_reduction_factor", float, "")
    _find_text_fact([r'(?:RCC\s+GRADE)[\s:=]+([^\n\r]+)'], "rcc_grade")
    _find_fact(pages, [r'(?:reinft\s+steel\s+grade)[^\d]{0,20}(\d+(?:\.\d+)?)'], "reinforcement_grade_mpa", float, "MPa")
    _find_fact(pages, [r'(?:foundations?)[\s:\-]+(\d+(?:\.\d+)?)\s*mm'], "foundation_clear_cover_mm", float, "mm")
    _find_fact(pages, [r'(?:columns?)[\s:\-]+(\d+(?:\.\d+)?)\s*mm'], "column_clear_cover_mm", float, "mm")
    _find_fact(pages, [r'(?:slabs?)[\s:\-]+(\d+(?:\.\d+)?)\s*mm'], "slab_clear_cover_mm", float, "mm")
    _find_fact(pages, [r'(?:altitude)[\s:\-=]+(\d+(?:\.\d+)?)\s*meters?'], "site_altitude_m", float, "m")
    _find_fact(pages, [r'(\d+)\s+Nos\s+Staircase'], "staircase_count", int, "")
    _find_fact(pages, [r'(\d+)\s+Nos\s+Lift\s+Well'], "lift_well_count", int, "")

    # ── 3. Bridge & Flyover Parameters ────────────────────────────────────────
    _find_fact(pages, [
        r'(?:bridge\s+carriageway|bridge\s+deck\s+width|deck\s+width)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "bridge_carriageway_width_m", float, "m")

    _find_fact(pages, [
        r'(?:bridge\s+span|span\s+length|clear\s+span)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter)?',
    ], "bridge_span_m", float, "m")

    _find_fact(pages, [
        r'(?:girder\s+depth|depth\s+of\s+girder)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter|mm)?',
    ], "girder_depth_m", float, "m")
    _find_text_fact([r'(?:foundation\s+type|type\s+of\s+foundation)[\s:\-=]+([^\n\r]+)'], "foundation_type")
    _find_text_fact([r'(?:bearing\s+type|type\s+of\s+bearing)[\s:\-=]+([^\n\r]+)'], "bearing_type")
    _find_text_fact([r'(?:(?:bridge|superstructure|substructure)\s+design\s+parameters?)[\s:\-=]+([^\n\r]+)'], "bridge_design_parameters")

    # ── 4. Drainage & Sewerage Parameters ─────────────────────────────────────
    _find_fact(pages, [
        r'(?:sewer\s+diameter|pipe\s+diameter|dia\s+of\s+pipe)[\s:\-=]+(\d+(?:\.\d+)?)\s*mm',
    ], "min_sewer_diameter_mm", float, "mm")

    _find_fact(pages, [
        r'(?:drainage\s+capacity|design\s+discharge|peak\s+discharge)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:lps|l/s|cumec)',
    ], "drainage_capacity_lps", float, "lps")
    _find_text_fact([r'(?:drain\s+(?:size|dimensions?)|size\s+of\s+drain)[\s:\-=]+([^\n\r]+)'], "drain_dimensions")
    _find_fact(pages, [r'(?:drain(?:age)?\s+slope|longitudinal\s+slope)[\s:\-=]+(\d+(?:\.\d+)?)\s*%'], "drain_slope_pct", float, "%")
    _find_text_fact([r'(cross\s+drainage[^\n\r]{0,160})'], "cross_drainage")
    _find_text_fact([r'(side\s+drainage[^\n\r]{0,160}|side\s+drains?[^\n\r]{0,160})'], "side_drainage")

    return facts


# ══════════════════════════════════════════════════════════════════════════════
# SUBSYSTEM 3B: DETERMINISTIC 0–100 RISK SCORING & RECOMMENDATION ENGINE
# ══════════════════════════════════════════════════════════════════════════════

def extract_facts_from_diagrams(
    pages: list[dict],
    project_type: Optional[str] = None,
) -> dict[str, Any]:
    """
    Run the SAME fact extraction over text recovered from figures and drawings.

    The diagram OCR pass already existed and already worked — it just fed
    nothing. Its output was counted in the metadata and then dropped, because
    every extractor reads page["text"] and the diagram text lives under its own
    key, deliberately kept out of the body text so drawing callouts cannot
    corrupt the budget and BOQ regexes.

    So it enters here instead: same patterns, same plausibility gates, its own
    page-numbered provenance, and stamped OCR_DIAGRAM so a value read off a
    cross-section drawing is never mistaken for one stated in the text.
    """
    diagram_pages = [
        {
            "page": p.get("page"),
            "text": p.get("diagram_text") or "",
            "extraction_method": "OCR_DIAGRAM",
        }
        for p in pages
        if (p.get("diagram_text") or "").strip()
    ]
    if not diagram_pages:
        return {}
    return _extract_technical_facts(
        diagram_pages, project_type=project_type, source_override="OCR_DIAGRAM"
    )


def merge_diagram_facts(
    facts: dict[str, Any], diagram_facts: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """
    Fill gaps from diagram OCR without ever overwriting native text.

    Precedence: native text > native table > page OCR > diagram OCR. Where the
    drawing disagrees with a fact already read from the text, the text stands
    and the drawing's value is attached as an alternative, flagged ambiguous —
    a conflict between the specification and the drawing is exactly the kind of
    thing a reviewer should see rather than have silently resolved.
    """
    filled: list[str] = []
    for field, record in diagram_facts.items():
        existing = facts.get(field)
        if existing is None:
            facts[field] = record
            filled.append(field)
        elif existing.get("value") != record.get("value"):
            alternatives = existing.setdefault("alternatives", [])
            if len(alternatives) < 3:
                alternatives.append({
                    "value": record.get("value"),
                    "page": record.get("page"),
                    "snippet": record.get("snippet"),
                    "extraction_method": "OCR_DIAGRAM",
                })
                existing["ambiguous"] = True
    return facts, filled


def calculate_deterministic_risk_score(
    cost_variance_pct: Optional[float],
    boq_completeness: str,
    technical_findings: list[dict],
    clearance_findings: list[dict],
) -> dict[str, Any]:
    """
    Two independent axes, deliberately not summed into one number:

      DEFECT SCORE (0–100)      what the document actually got WRONG
        - Cost variance > 10%: +20   (> 25%: +30)
        - Mandatory rule FAIL: +20 each
        - Clearance MISSING:   +15 each   (checked, and absent)
        - Clearance EXPIRED:   +10 each

      EVIDENCE COVERAGE (0–100%) how much of the document we could READ
        - Every applicable technical rule, every clearance, and the BOQ count
          as one evidence slot each; a slot is covered when it produced a real
          verdict rather than INSUFFICIENT_EVIDENCE / NOT_CHECKED.

    Missing evidence is NOT a defect. The previous scoring charged
    INSUFFICIENT_EVIDENCE at +3 and unfound clearances at +6, which saturated
    both buckets on any real DPR: two genuine 281- and 716-page DPRs both scored
    85/100 CRITICAL "escalate to vigilance" with zero actual contradictions
    found. A document Atlas cannot read is not a document that is corrupt.

    So when coverage is low and defects are absent, the answer is
    INSUFFICIENT_EVIDENCE — ask for the missing pages, do not accuse anyone.

    `total_risk_score` is retained as an alias of the defect score for
    backward compatibility with stored baselines and the dashboard.
    """
    # ── Axis 1: DEFECTS — things that are demonstrably wrong ─────────────────
    defect_score = 0.0
    cost_notes: list[str] = []

    if cost_variance_pct is not None and cost_variance_pct > 25.0:
        defect_score += 30.0
        cost_notes.append(f"Cost variance {round(cost_variance_pct, 1)}% exceeds 25% (+30 pts)")
    elif cost_variance_pct is not None and cost_variance_pct > 10.0:
        defect_score += 20.0
        cost_notes.append(f"Cost variance {round(cost_variance_pct, 1)}% exceeds 10% tolerance (+20 pts)")

    tech_fails = sum(
        1 for f in technical_findings
        if f.get("status") == "FAIL" and f.get("severity") == "mandatory"
    )
    clear_missing = sum(1 for c in clearance_findings if c.get("status") == "MISSING")
    clear_expired = sum(1 for c in clearance_findings if c.get("status") in ("EXPIRED", "WARNING"))

    defect_score += tech_fails * 20.0
    defect_score += clear_missing * 15.0
    defect_score += clear_expired * 10.0
    defect_score = round(min(100.0, max(0.0, defect_score)), 1)

    # ── Axis 2: EVIDENCE COVERAGE — how much could be assessed at all ────────
    UNCOVERED = ("INSUFFICIENT_EVIDENCE", "NOT_CHECKED", "UNKNOWN", None)

    tech_applicable = [f for f in technical_findings if f.get("status") != "NOT_APPLICABLE"]
    tech_covered = [f for f in tech_applicable if f.get("status") not in UNCOVERED]
    clear_applicable = [c for c in clearance_findings if c.get("status") != "NOT_APPLICABLE"]
    clear_covered = [c for c in clear_applicable if c.get("status") not in UNCOVERED]

    boq_covered = 1 if boq_completeness == "COMPLETE" else 0
    boq_note = (
        "BOQ schedule read in full"
        if boq_covered else
        f"BOQ evidence incomplete (completeness='{boq_completeness}')"
    )

    evidence_slots = len(tech_applicable) + len(clear_applicable) + 1
    evidence_covered = len(tech_covered) + len(clear_covered) + boq_covered
    coverage_pct = round((evidence_covered / evidence_slots) * 100.0, 1) if evidence_slots else 0.0

    if coverage_pct >= 60.0:
        assessability = "ASSESSABLE"
    elif coverage_pct >= 30.0:
        assessability = "PARTIALLY_ASSESSABLE"
    else:
        assessability = "INSUFFICIENT_EVIDENCE"

    # ── Recommendation: a 2-D lookup, not a single threshold ─────────────────
    if coverage_pct < 50.0 and defect_score <= 25.0:
        recommendation = "INSUFFICIENT_EVIDENCE"
        rec_label = "Insufficient evidence to assess — request the missing documentation"
        risk_level = "UNKNOWN"
    elif defect_score <= 25.0:
        recommendation = "APPROVE"
        rec_label = "Recommended for Project Sanction"
        risk_level = "LOW"
    elif defect_score <= 50.0:
        recommendation = "APPROVE_WITH_CONDITIONS"
        rec_label = "Approve with Conditional Clearances"
        risk_level = "MODERATE"
    elif defect_score <= 75.0:
        recommendation = "SEND_BACK"
        rec_label = "Return to Contractor for Correction"
        risk_level = "HIGH"
    else:
        recommendation = "ESCALATE_TO_VIGILANCE"
        rec_label = "Escalate to Vigilance / Technical Audit Cell"
        risk_level = "CRITICAL"

    return {
        # Defect axis (total_risk_score kept as the legacy alias)
        "total_risk_score": defect_score,
        "defect_score": defect_score,
        "compliance_pct": round(100.0 - defect_score, 1),
        "risk_level": risk_level,
        "recommendation": recommendation,
        "recommendation_label": rec_label,
        # Evidence axis
        "evidence_coverage_pct": coverage_pct,
        "assessability": assessability,
        "evidence_slots": evidence_slots,
        "evidence_covered": evidence_covered,
        "breakdown": {
            "cost_integrity_risk": {"score": defect_score if cost_notes else 0.0, "notes": cost_notes},
            "technical_defects": {
                "mandatory_fails": tech_fails,
                "applicable": len(tech_applicable),
                "covered": len(tech_covered),
                "uncovered": len(tech_applicable) - len(tech_covered),
            },
            "clearance_defects": {
                "missing": clear_missing,
                "expired": clear_expired,
                "applicable": len(clear_applicable),
                "covered": len(clear_covered),
                "uncovered": len(clear_applicable) - len(clear_covered),
            },
            "boq_evidence": {"covered": bool(boq_covered), "note": boq_note},
        },
    }


def _boq_total_cr(boq_items: list[dict]) -> tuple[float, str]:
    """
    Total the BOQ in crore, and say how the unit was decided.

    Preference order:
      1. `amount_cr` captured at extraction time from the column header —
         authoritative, since the header names the unit outright.
      2. Per-item magnitude. Judging by the TOTAL is wrong: a genuine
         rupee-denominated BOQ summing to under ₹1 crore used to be read as
         crore, inflating it by 10^7. Individual line amounts separate the two
         cases cleanly — a rupee figure is large, a crore figure is small.
    """
    if not boq_items:
        return 0.0, "no_items"

    declared = [b["amount_cr"] for b in boq_items if b.get("amount_cr") is not None]
    if len(declared) == len(boq_items):
        return round(sum(declared), 2), "column_header"

    amounts = [float(b.get("amount") or 0.0) for b in boq_items]
    non_zero = [a for a in amounts if a > 0]
    if not non_zero:
        return 0.0, "empty"

    if statistics.median(non_zero) >= 1_00_000:
        return round(sum(amounts) / 1_00_00_000, 2), "inferred_rupees"
    return round(sum(amounts), 2), "inferred_crore"


# ══════════════════════════════════════════════════════════════════════════════
# SUBSYSTEM 4: DETERMINISTIC CONSISTENCY CHECKS
# ══════════════════════════════════════════════════════════════════════════════

def run_consistency_checks(
    sanctioned_budget_cr: Optional[float],
    duration_months: Optional[float],
    milestones: list[dict],
    boq_items: list[dict],
    boq_completeness: str,
    budget_candidates: Optional[list[dict]] = None,
    identity: Optional[dict] = None,
    commencement_date: Optional[str] = None,
    completion_date: Optional[str] = None,
    financial_summary: Optional[dict] = None,
) -> dict[str, Any]:
    """
    Run all deterministic consistency checks.
    No check ever has a hardcoded PASS — all evaluate actual data.
    """
    checks = []
    financial_summary = financial_summary or {}
    financial_summary_reconciled = False
    if financial_summary.get("total_cr") is not None:
        expected_total = float(financial_summary["total_cr"])
        actual_total = float(financial_summary.get("reconciled_total_cr") or 0)
        difference = abs(actual_total - expected_total) / max(expected_total, 1) * 100
        financial_summary_reconciled = difference <= 1
        checks.append({
            "check_name": "Financial Summary Reconciliation",
            "inputs": financial_summary,
            "expected": f"₹{expected_total} Cr",
            "actual": f"₹{round(actual_total, 4)} Cr",
            "status": "PASS" if financial_summary_reconciled else "FAIL",
            "reason": "" if financial_summary_reconciled else f"Labelled subtotal and add-ons differ from the stated total by {round(difference, 2)}%.",
            "provenance": [financial_summary.get("page")],
        })

    distinct_budgets = sorted({round(float(item["value_cr"]), 4) for item in (budget_candidates or []) if item.get("value_cr") is not None})
    if len(distinct_budgets) > 1:
        spread = (max(distinct_budgets) - min(distinct_budgets)) / max(distinct_budgets) * 100
        checks.append({
            "check_name": "Project Cost Statement Consistency",
            "inputs": [f"₹{value} Cr" for value in distinct_budgets],
            "expected": "Material project-cost statements agree",
            "actual": f"{len(distinct_budgets)} distinct totals ({round(spread, 2)}% spread)",
            "status": "FAIL" if spread > 5 else "WARNING",
            "reason": "Conflicting project-cost totals were extracted from labelled statements.",
            "provenance": [item.get("page") for item in (budget_candidates or [])],
        })

    identity = identity or {}
    primary_name = identity.get("project_name")
    alternate_names = [item for item in (identity.get("provenance", {}).get("alternate_project_names") or []) if item.get("value")]
    conflicting_names = [item for item in alternate_names if primary_name and item["value"].casefold() != primary_name.casefold()]
    primary_location = identity.get("location")
    alternate_locations = [item for item in (identity.get("provenance", {}).get("alternate_locations") or []) if item.get("value")]
    conflicting_locations = [item for item in alternate_locations if primary_location and item["value"].casefold() != primary_location.casefold()]
    if conflicting_names or conflicting_locations:
        checks.append({
            "check_name": "Project Identity and Location Consistency",
            "inputs": {"project_name": primary_name, "location": primary_location},
            "expected": "No explicitly labelled alternate identity/location conflicts",
            "actual": {"alternate_names": conflicting_names, "alternate_locations": conflicting_locations},
            "status": "FAIL",
            "reason": "The DPR contains explicitly labelled conflicting project identity or location values.",
            "provenance": [item.get("page") for item in conflicting_names + conflicting_locations],
        })

    if commencement_date and completion_date and completion_date < commencement_date:
        checks.append({
            "check_name": "Project Date Order",
            "inputs": {"start_date": commencement_date, "completion_date": completion_date},
            "expected": "Completion date is on or after start date",
            "actual": f"{commencement_date} to {completion_date}",
            "status": "FAIL",
            "reason": "Project completion date precedes project start date.",
            "provenance": [],
        })

    # 1. Milestone physical weightage sum → 100%
    if milestones:
        weights = [m.get("physical_weightage_pct") for m in milestones if m.get("physical_weightage_pct") is not None]
        if weights:
            total_weight = sum(weights)
            is_100 = 98.0 <= total_weight <= 102.0
            checks.append({
                "check_name": "Milestone Physical Weightage Sum",
                "inputs": f"{len(weights)} milestones with explicit weightage",
                "expected": "100.0%",
                "actual": f"{round(total_weight, 2)}%",
                "status": "PASS" if is_100 else "FAIL",
                "reason": "" if is_100 else f"Sum is {round(total_weight,2)}%, expected 98–102%.",
                "provenance": [m.get("source_page") for m in milestones if m.get("physical_weightage_pct") is not None],
            })
        else:
            checks.append({
                "check_name": "Milestone Physical Weightage Sum",
                "inputs": f"{len(milestones)} milestones but none have explicit weightage",
                "expected": "100.0%",
                "actual": "NOT_CHECKED",
                "status": "NOT_CHECKED",
                "reason": "No milestone weightage values were reliably extracted.",
                "provenance": [],
            })

        reversed_dates = [m for m in milestones if m.get("start_date") and m.get("end_date") and m["end_date"] < m["start_date"]]
        missing_dates = [m for m in milestones if not m.get("start_date") or not m.get("end_date")]
        if reversed_dates:
            checks.append({
                "check_name": "Milestone Date Order",
                "inputs": len(milestones),
                "expected": "Every dated milestone finishes on or after it starts",
                "actual": [m.get("description") for m in reversed_dates],
                "status": "FAIL",
                "reason": "One or more milestone completion dates precede their start dates.",
                "provenance": [m.get("source_page") for m in reversed_dates],
            })
        if missing_dates:
            checks.append({
                "check_name": "Milestone Date Completeness",
                "inputs": len(milestones),
                "expected": "Start and completion dates for each milestone",
                "actual": [m.get("description") for m in missing_dates],
                "status": "WARNING",
                "reason": "One or more milestones have a missing start or completion date.",
                "provenance": [m.get("source_page") for m in missing_dates],
            })

    # 2. Milestone financial total vs sanctioned budget
    if sanctioned_budget_cr and milestones:
        fin_vals = [m.get("financial_value_cr") for m in milestones if m.get("financial_value_cr") is not None]
        if fin_vals:
            total_fin = sum(fin_vals)
            diff_pct = abs(total_fin - sanctioned_budget_cr) / sanctioned_budget_cr * 100.0
            is_reconciled = diff_pct <= 5.0
            checks.append({
                "check_name": "Milestone Financial Value Reconciliation",
                "inputs": f"Sanctioned ₹{sanctioned_budget_cr} Cr; {len(fin_vals)} milestone values",
                "expected": f"₹{sanctioned_budget_cr} Cr (±5%)",
                "actual": f"₹{round(total_fin, 2)} Cr",
                "status": "PASS" if is_reconciled else "WARNING",
                "reason": f"Variance: {round(diff_pct,2)}%" if not is_reconciled else "",
                "provenance": [m.get("source_page") for m in milestones if m.get("financial_value_cr") is not None],
            })
        else:
            checks.append({
                "check_name": "Milestone Financial Value Reconciliation",
                "inputs": f"Sanctioned ₹{sanctioned_budget_cr} Cr; {len(milestones)} milestones but none carry a financial value",
                "expected": f"₹{sanctioned_budget_cr} Cr (±5%)",
                "actual": "NOT_CHECKED",
                "status": "NOT_CHECKED",
                "reason": "No milestone financial values were reliably extracted.",
                "provenance": [],
            })

    # 3. BOQ aggregate cost vs budget — ONLY reconcile if BOQ is COMPLETE
    if sanctioned_budget_cr and boq_items:
        total_boq_cr, _boq_unit_basis = _boq_total_cr(boq_items)

        if financial_summary.get("direct_subtotal_cr") is not None:
            direct_subtotal = float(financial_summary["direct_subtotal_cr"])
            diff_pct = abs(direct_subtotal - sanctioned_budget_cr) / sanctioned_budget_cr * 100.0
            subtotal_matches_boq = direct_subtotal is not None and abs(float(direct_subtotal) - total_boq_cr) / max(float(direct_subtotal), 1) <= 0.01
            is_reconciled = diff_pct <= 10.0 or (financial_summary_reconciled and subtotal_matches_boq)
            checks.append({
                "check_name": "BOQ Aggregate Cost Verification",
                "inputs": f"Sanctioned ₹{sanctioned_budget_cr} Cr; {len(boq_items)} BOQ rows (unit basis: {_boq_unit_basis})",
                "expected": f"₹{sanctioned_budget_cr} Cr (±10%)",
                "actual": f"₹{direct_subtotal} Cr",
                "status": "PASS" if is_reconciled else "FAIL",
                "reason": f"BOQ total variance: {round(diff_pct,2)}% from sanctioned budget." if not is_reconciled else "",
                "provenance": list(set(b.get("source_page") for b in boq_items if b.get("source_page"))),
            })
        else:
            checks.append({
                "check_name": "BOQ Aggregate Cost Verification",
                "inputs": f"{len(boq_items)} BOQ rows extracted (completeness={boq_completeness})",
                "expected": f"₹{sanctioned_budget_cr} Cr",
                "actual": f"₹{total_boq_cr} Cr (PARTIAL — not authoritative)",
                "status": "WARNING",
                "reason": "No labelled BOQ subtotal was extracted, so line-item coverage cannot be proven complete.",
                "provenance": list(set(b.get("source_page") for b in boq_items if b.get("source_page"))),
            })

    # 4. BOQ line-item arithmetic check
    arithmetic_fails = []
    for b in boq_items:
        qty = b.get("quantity", 0) or 0
        rate = b.get("rate", 0) or 0
        amount = b.get("amount", 0) or 0
        if qty > 0 and rate > 0:
            expected = round(qty * rate, 0)
            actual = round(amount, 0)
            if abs(expected - actual) / max(actual, 1) > 0.01:
                arithmetic_fails.append({
                    "item": b.get("item_id"),
                    "expected": expected,
                    "actual": actual,
                    "page": b.get("source_page"),
                })
    if boq_items and any(b.get("quantity") and b.get("rate") for b in boq_items):
        checks.append({
            "check_name": "BOQ Line-Item Arithmetic Verification",
            "inputs": f"{len(boq_items)} BOQ rows",
            "expected": "qty × rate = amount (±1%)",
            "actual": f"{len(arithmetic_fails)} discrepancies found",
            "status": "PASS" if not arithmetic_fails else "FAIL",
            "reason": f"Arithmetic errors: {arithmetic_fails[:3]}" if arithmetic_fails else "",
            "provenance": list(set(b.get("source_page") for b in boq_items)),
        })

    duplicate_groups: dict[tuple[str, float], list[dict]] = {}
    for item in boq_items:
        description = re.sub(r"\W+", " ", str(item.get("description") or "").lower()).strip()
        amount = round(float(item.get("amount") or 0), 2)
        if description and amount:
            duplicate_groups.setdefault((description, amount), []).append(item)
    duplicates = [items for items in duplicate_groups.values() if len({str(item.get("item_id")) for item in items}) > 1]
    if duplicates:
        checks.append({
            "check_name": "Duplicate BOQ Line Detection",
            "inputs": f"{len(boq_items)} BOQ rows",
            "expected": "No duplicated description/amount under different item IDs",
            "actual": [[item.get("item_id") for item in group] for group in duplicates],
            "status": "FAIL",
            "reason": "Potential duplicate BOQ rows were extracted under different item identifiers.",
            "provenance": sorted({item.get("source_page") for group in duplicates for item in group if item.get("source_page")}),
        })

    # 5. Missing mandatory baseline fields
    mandatory = {
        "sanctioned_budget_cr": sanctioned_budget_cr,
        "duration_months": duration_months,
        "milestones": milestones,
    }
    missing = [k for k, v in mandatory.items() if not v]
    checks.append({
        "check_name": "Mandatory Baseline Field Completeness",
        "inputs": list(mandatory.keys()),
        "expected": "All present",
        "actual": f"Missing: {missing}" if missing else "All present",
        "status": "PASS" if not missing else "WARNING",
        "reason": f"Fields not extracted: {missing}" if missing else "",
        "provenance": [],
    })

    return {
        "total_checks_run": len(checks),
        "passed": sum(1 for c in checks if c["status"] == "PASS"),
        "failed": sum(1 for c in checks if c["status"] == "FAIL"),
        "warnings": sum(1 for c in checks if c["status"] == "WARNING"),
        "not_checked": sum(1 for c in checks if c["status"] == "NOT_CHECKED"),
        "checks": checks,
    }


# ══════════════════════════════════════════════════════════════════════════════
# SUBSYSTEM 5: COMPLIANCE EVALUATION (full corpus, no silent skipping)
# ══════════════════════════════════════════════════════════════════════════════

def evaluate_compliance_full(
    project_type: str,
    facts: dict,
    pages: list[dict],
) -> dict[str, Any]:
    """
    Evaluate the COMPLETE rule corpus. No rules are silently skipped.

    For 'all' project_type rules:
      These are CAG/CVC violation rules that check dotted-path fields like
      violations.violations.planning.faulty_topographical_survey.
      We evaluate them via text-based violation detection on the document pages.

    Rule accounting:
      total_loaded = evaluated + explicitly_skipped (with reason)
    """
    from compliance_corpus import load_rules_master, evaluate_single_rule
    from violations_schema import VIOLATIONS_DICT

    corpus = load_rules_master()
    all_rules = corpus.get("rules", [])

    findings = []
    rule_accounting = {
        "total_loaded": len(all_rules),
        "evaluated": 0,
        "passed": 0,
        "failed": 0,
        "warnings": 0,
        "not_checked": 0,
        "insufficient_evidence": 0,
        "not_applicable": 0,
        "skipped": 0,
        "skipped_reasons": [],
        "silent_drops": 0,
    }

    # Build text-based violation evidence from DPR pages
    violation_facts = _detect_violation_indicators(pages, VIOLATIONS_DICT)

    for rule in all_rules:
        rule_pt = rule.get("project_type", "all").lower()

        # Determine applicability
        is_global = rule_pt == "all"
        is_applicable = is_global or rule_pt == project_type.lower()

        if not is_applicable:
            rule_accounting["skipped"] += 1
            rule_accounting["skipped_reasons"].append({
                "rule_id": rule.get("rule_id"),
                "reason": f"project_type='{rule_pt}' does not match current project type '{project_type}'",
            })
            continue

        # For 'all' CAG/CVC rules: evaluate against text-derived violation facts
        if is_global:
            result = _evaluate_cag_rule(rule, violation_facts, pages)
        else:
            # Sector-specific rules: evaluate against extracted technical facts
            flat_facts = {k: v["value"] if isinstance(v, dict) and "value" in v else v
                         for k, v in facts.items()}
            result = evaluate_single_rule(rule, flat_facts)

        if result is None:
            rule_accounting["not_applicable"] += 1
            continue

        rule_accounting["evaluated"] += 1
        status = result.get("status", "NOT_CHECKED")
        if status == "PASS":
            rule_accounting["passed"] += 1
        elif status == "FAIL":
            rule_accounting["failed"] += 1
        elif status == "WARNING":
            rule_accounting["warnings"] += 1
        elif status == "INSUFFICIENT_EVIDENCE":
            rule_accounting["insufficient_evidence"] += 1
        else:
            rule_accounting["not_checked"] += 1

        findings.append(result)

    # Add clearance findings (these are always appended after rule corpus)
    clearance_findings = validate_clearances_from_pages(pages)
    findings.extend(clearance_findings)

    return {
        "findings": findings,
        "accounting": rule_accounting,
        "clearance_findings_count": len(clearance_findings),
    }


def _detect_violation_indicators(pages: list[dict], violations_dict: dict) -> dict[str, Any]:
    """
    For each CAG/CVC violation, search the DPR text for evidence of that violation.

    If the DPR text explicitly states a violation is present → value = 1 (violation found)
    If the DPR explicitly clears it → value = 0 (no violation)
    If no evidence → value = None (NOT_CHECKED)

    The dotted path in rules_master.json uses "violations.violations.*" as key,
    but violations_schema.py uses "violations.*" — we strip one "violations." prefix.
    """
    full_text = "\n".join(p.get("text","") for p in pages).lower()
    violation_facts: dict[str, Any] = {}

    # Keyword hints for common violation categories
    VIOLATION_KEYWORDS: dict[str, list[str]] = {
        "planning.faulty_topographical_survey": ["topographical survey", "topo survey", "survey inadequate", "missing survey"],
        "planning.inadequate_soil_testing": ["soil test", "geotechnical", "soil investigation", "cbr"],
        "planning.faulty_hydrological_survey": ["hydrological", "flood plain", "drainage survey"],
        "planning.poor_traffic_forecasting": ["traffic survey", "traffic count", "pcu", "traffic projection"],
        "clearances.land_acquisition_incomplete": ["land acquisition", "row not", "possession not", "land not handed"],
        "clearances.missing_forest_clearance": ["forest clearance", "tree felling", "stage i clearance", "stage ii"],
        "clearances.missing_environmental_clearance": ["environmental clearance", "eia", "moef", "moefcc"],
        "clearances.right_of_way_not_secured": ["right of way", "row handed", "row not handed", "row pending"],
        "financial.ineligible_bidder_awarded": ["ineligible bidder", "disqualified", "l1 rejected"],
        "financial.cost_overrun_due_to_scope_change": ["cost overrun", "scope change", "revised estimate", "excess expenditure"],
        "financial.irregular_grant_of_extension_of_time": ["extension of time", "eot", "liquidated damages", "ld waived"],
        "execution.use_of_substandard_cement": ["substandard cement", "cement test failed", "cube test failure"],
        "execution.poor_bitumen_quality": ["bitumen quality", "bitumen test", "pavement defect", "stripping"],
        "execution.absence_of_quality_assurance_plan": ["quality assurance plan", "qap", "quality control"],
        "execution.delayed_milestone_achievement": ["milestone not achieved", "milestone delayed", "physical progress delayed"],
        "execution.non_compliance_with_safety_norms": ["safety violation", "accident", "fatality", "safety non-compliance"],
        "operations.premature_tolling": ["premature toll", "toll before cod", "toll before completion"],
        "legal.pending_court_cases_halting_work": ["court case", "stay order", "injunction", "writ petition"],
    }

    for violation_path, question_text in violations_dict.items():
        # Normalize path: remove leading "violations."
        short_path = violation_path.removeprefix("violations.")
        rule_path = f"violations.{short_path}"  # as expected by rules_master

        # Look up keywords for this violation
        kw_list = VIOLATION_KEYWORDS.get(short_path, [])
        kw_list += [word.lower() for word in question_text.split() if len(word) > 5][:3]

        evidence_found = any(kw.lower() in full_text for kw in kw_list)

        if evidence_found:
            # Evidence of possible violation present — mark as potential violation
            # (value=1 means violation indicator present; rule checks == 0, so this → FAIL)
            violation_facts[f"violations.{short_path}"] = 1
        else:
            # No evidence in document — NOT_CHECKED (not auto-pass)
            violation_facts[f"violations.{short_path}"] = None

    return violation_facts


def _evaluate_cag_rule(rule: dict, violation_facts: dict, pages: list[dict]) -> Optional[dict]:
    """
    Evaluate a CAG/CVC 'all' rule against text-derived violation indicators.

    Semantic correction:
    - If the violation keyword is present in the DPR, that means the topic is mentioned,
      NOT that the violation occurred. A DPR that mentions "soil investigation" is
      discussing it, not failing it.
    - FAIL requires explicit negative/violation language adjacent to the keyword:
      e.g., "soil investigation not conducted", "land acquisition incomplete", "rejected".
    - Keyword presence alone → INSUFFICIENT_EVIDENCE.
    - No keyword → NOT_CHECKED.
    """
    req = rule.get("requires", {})
    field = req.get("field", "")
    operator = req.get("operator", "==")
    expected_val = req.get("value", 0)

    # Normalize the field path
    lookup_key = field.replace("violations.violations.", "violations.", 1)

    actual = violation_facts.get(lookup_key)

    base = {
        "rule_id": rule.get("rule_id"),
        "category": rule.get("category"),
        "field": field,
        "required": f"{operator} {expected_val}",
        "source_document": rule.get("source_document", "CAG / CVC Audit Manual"),
        "clause_ref": rule.get("clause_ref", ""),
        "severity": rule.get("severity", "mandatory"),
        "remedy_hint": rule.get("remedy_hint", ""),
        "page_number": None,
        "evidence_text": None,
        "confidence": 0.6,
    }

    if actual is None:
        # No topic keywords found at all — cannot evaluate
        base.update(
            actual=None,
            status="NOT_CHECKED",
            reason=f"No references to '{rule.get('title', field)}' found in document. Rule not evaluated.",
        )
        return base

    # actual == 1 means keyword was found in text
    # This does NOT mean a violation occurred — it means the topic is mentioned.
    # We need explicit violation language to escalate to FAIL.
    if operator == "==" and expected_val == 0 and actual == 1:
        # Topic is mentioned — but we cannot confirm a violation from keyword presence alone
        base.update(
            actual=actual,
            status="INSUFFICIENT_EVIDENCE",
            reason=(
                f"Document mentions topics related to '{rule.get('title', field)}'. "
                f"Keyword presence alone does not establish a compliance violation. "
                f"Manual review required to determine actual compliance status."
            ),
            confidence=0.5,
        )
        return base

    if operator == "==" and actual == expected_val:
        base.update(actual=actual, status="PASS", reason="")
    else:
        base.update(
            actual=actual,
            status="NOT_CHECKED",
            reason=f"Unsupported operator/value combination: {operator} {expected_val}",
        )

    return base


# ══════════════════════════════════════════════════════════════════════════════
# PRIMARY PIPELINE ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

def process_dpr_file_v2(
    pdf_path: str,
    file_name: str,
    project_type: str = "road",
) -> dict[str, Any]:
    """
    Production-grade Atlas DPR ingestion pipeline.

    Returns a complete structured result consumed by api_router.
    Preserves backward compatibility with api_router.py.
    """
    # ── Stage 1: Parse document (single PDF read) ─────────────────────────────
    doc = parse_document(pdf_path)

    # Legacy page format for existing validators
    legacy_pages = doc.all_text_chunks

    # ── Stage 2: Document Classification ─────────────────────────────────────
    classification = classify_document(doc)
    classification_requires_review = (
        classification.get("is_valid_dpr") is not True
        or float(classification.get("confidence") or 0.0) < MIN_DPR_CLASSIFICATION_CONFIDENCE
    )

    # ── Stage 3: Pre-flight Validation ───────────────────────────────────────
    validation_result = validate_dpr_preflight(legacy_pages, file_name, doc.metadata.file_size_bytes)

    # If classifier says NOT a DPR — override validation to rejected
    if classification["is_valid_dpr"] is False:
        return {
            "is_valid": False,
            "sha256": doc.metadata.sha256,
            "file_name": file_name,
            "file_size_bytes": doc.metadata.file_size_bytes,
            "page_count": doc.metadata.pages_processed,
            "validation_errors": [
                f"Document classified as '{classification['document_type']}': {classification['reason']}"
            ],
            "validation_warnings": validation_result.get("warnings", []),
            "classification": classification,
            "document_stats": doc.to_validation_details(),
            "baseline": None,
            "compliance_findings": [],
            "compliance_accounting": {},
        }

    if not validation_result["is_valid"]:
        return {
            "is_valid": False,
            "sha256": doc.metadata.sha256,
            "file_name": file_name,
            "file_size_bytes": doc.metadata.file_size_bytes,
            "page_count": doc.metadata.pages_processed,
            "validation_errors": validation_result["errors"],
            "validation_warnings": validation_result["warnings"],
            "classification": classification,
            "document_stats": doc.to_validation_details(),
            "baseline": None,
            "compliance_findings": [],
            "compliance_accounting": {},
        }

    # ── Stage 4: Structured Extraction ───────────────────────────────────────
    budget_detail = _extract_budget_detailed(legacy_pages)
    budget_cr = budget_detail["value_cr"]
    budget_page = budget_detail["page"]
    budget_snippet = budget_detail["snippet"]
    timeline = _extract_timeline_and_dates(legacy_pages)
    ident = _extract_project_identifiers(legacy_pages)
    milestones = _extract_milestones(legacy_pages, budget_cr)
    boq_items, boq_completeness = _extract_boq_items(legacy_pages)
    financial_summary = _extract_financial_summary(legacy_pages, budget_cr)
    facts = _extract_technical_facts(legacy_pages, project_type=project_type)

    # Text recovered from figures/drawings runs through the same extractor and
    # fills only the gaps — see merge_diagram_facts for the precedence rule.
    diagram_facts = extract_facts_from_diagrams(legacy_pages, project_type=project_type)
    facts, diagram_filled_fields = merge_diagram_facts(facts, diagram_facts)

    # ── Stage 5: Consistency Checks ──────────────────────────────────────────
    consistency = run_consistency_checks(
        sanctioned_budget_cr=budget_cr,
        duration_months=timeline["duration_months"],
        milestones=milestones,
        boq_items=boq_items,
        boq_completeness=boq_completeness,
        budget_candidates=budget_detail.get("candidates", []),
        identity=ident,
        commencement_date=timeline.get("commencement_date"),
        completion_date=timeline.get("target_completion_date"),
        financial_summary=financial_summary,
    )

    # ── Stage 6: Full Compliance Evaluation ──────────────────────────────────
    compliance_result = evaluate_compliance_full(
        project_type=project_type,
        facts=facts,
        pages=legacy_pages,
    )
    all_findings = compliance_result["findings"]

    # ── Stage 6B: Deterministic 0–100 Risk Scoring & Recommendation ──────────
    cost_check = next((c for c in consistency.get("checks", []) if c.get("check_name") == "BOQ Aggregate Cost Verification"), None)
    cost_diff_pct = None
    if cost_check and cost_check.get("status") in ("WARNING", "FAIL"):
        try:
            m = re.search(r'([\d\.]+)%', cost_check.get("reason", ""))
            if m:
                cost_diff_pct = float(m.group(1))
        except Exception:
            pass

    clearance_categories = {
        "Statutory Clearances", "Clearance", "Clearances",
        "Clearances & Environmental", "Clearances & Forest",
        "Land Acquisition & RoW", "Local Approvals", "Utility Clearances",
    }
    clearance_findings = [f for f in all_findings if f.get("category") in clearance_categories]
    tech_findings = [f for f in all_findings if f.get("category") not in clearance_categories]

    risk_result = calculate_deterministic_risk_score(
        cost_variance_pct=cost_diff_pct,
        boq_completeness=boq_completeness,
        technical_findings=tech_findings,
        clearance_findings=clearance_findings,
    )
    consistency["risk_score"] = risk_result
    consistency["recommendation"] = risk_result["recommendation"]
    consistency["recommendation_label"] = risk_result["recommendation_label"]

    # ── Stage 7: Build Baseline Payload ──────────────────────────────────────
    # Flatten technical facts for storage (keep values, not provenance structs)
    flat_facts = {k: (v["value"] if isinstance(v, dict) and "value" in v else v)
                  for k, v in facts.items()}
    flat_facts_with_provenance = facts  # preserve full provenance for storage

    baseline_payload = {
        "project_name": ident.get("project_name"),
        "project_id": ident.get("project_id"),
        "location_name": ident.get("location"),
        "authority": ident.get("authority"),
        "contractor_name": ident.get("contractor"),
        "sanctioned_budget_cr": budget_cr,
        "duration_months": timeline.get("duration_months"),
        "start_date": timeline.get("commencement_date"),
        "end_date": timeline.get("target_completion_date"),
        "technical_specifications": flat_facts,
        "boq_items": boq_items,
        "boq_completeness": boq_completeness,
        "milestones": milestones,
        "provenance": {
            **ident.get("provenance", {}),
            # The full normalization trail, not just the crore number:
            # raw_value → unit → normalized_inr → value_cr, plus how the unit
            # was decided and any candidate that had to be left unresolved.
            "budget": {
                "page": budget_page,
                "snippet": budget_snippet,
                "raw_value": budget_detail.get("raw_value"),
                "unit": budget_detail.get("unit"),
                "unit_basis": budget_detail.get("basis"),
                "normalized_inr": budget_detail.get("normalized_inr"),
                "value_cr": budget_detail.get("value_cr"),
                "confidence": budget_detail.get("confidence"),
                "unresolved_candidates": budget_detail.get("unresolved_candidates"),
                "candidates": budget_detail.get("candidates", []),
                "conflicting_values_cr": budget_detail.get("conflicting_values_cr", []),
                "reason": budget_detail.get("reason"),
                "financial_summary": financial_summary,
                "extraction_method": budget_detail.get("extraction_method"),
            },
            "duration": {
                "page": timeline.get("duration_page"),
                "snippet": timeline.get("duration_snippet"),
                "extraction_method": _source_method(next((p for p in legacy_pages if p.get("page") == timeline.get("duration_page")), {})),
            },
            "commencement": {
                "page": timeline.get("commencement_page"),
                "date": timeline.get("commencement_date"),
                "extraction_method": _source_method(next((p for p in legacy_pages if p.get("page") == timeline.get("commencement_page")), {})),
            },
            "completion": {
                "page": timeline.get("completion_page"),
                "date": timeline.get("target_completion_date"),
                "extraction_method": _source_method(next((p for p in legacy_pages if p.get("page") == timeline.get("completion_page")), {})),
            },
            "boq": {
                "pages": [
                    p.get("page") for p in legacy_pages
                    if any(term in p.get("text", "").lower() for term in ("bill of quantities", "schedule of quantities"))
                ],
                "extraction_method": "table" if boq_items else None,
                "reason": None if boq_items else "BOQ references were found, but no table contained item, quantity, unit, rate, and amount columns.",
                "total_cr": _boq_total_cr(boq_items)[0] if boq_items else None,
            },
            "milestones": milestones,
            "technical_facts": facts,
            "diagram_ocr": {
                "fields_recovered": diagram_filled_fields,
                "pages_with_diagram_text": [
                    p.get("page") for p in legacy_pages if (p.get("diagram_text") or "").strip()
                ],
            },
        },
        "deterministic_checks": consistency,
        "technical_facts_with_provenance": flat_facts_with_provenance,
    }

    return {
        "is_valid": True,
        "sha256": doc.metadata.sha256,
        "file_name": file_name,
        "file_size_bytes": doc.metadata.file_size_bytes,
        "page_count": doc.metadata.pages_processed,
        "validation_errors": [],
        "validation_warnings": validation_result.get("warnings", []),
        "classification": classification,
        "classification_requires_review": classification_requires_review,
        "document_stats": doc.to_validation_details(),
        "baseline": baseline_payload,
        "compliance_findings": all_findings,
        "compliance_accounting": compliance_result["accounting"],
        "section_coverage": validation_result.get("section_coverage", {}),
    }


# ── Backward compatibility alias ──────────────────────────────────────────────
def process_dpr_file(pdf_path: str, file_name: str, project_type: str = "road") -> dict[str, Any]:
    """Backward-compatible entry point. Delegates to process_dpr_file_v2."""
    return process_dpr_file_v2(pdf_path, file_name, project_type)
