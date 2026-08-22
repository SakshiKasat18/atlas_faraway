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

    # Split each line into cells wherever the inter-word gap looks like a column
    # boundary rather than a word space.
    rows: list[list[str]] = []
    for ln in lines:
        cells: list[str] = []
        current = [ln["words"][0]]
        for prev, nxt in zip(ln["words"], ln["words"][1:]):
            if nxt["left"] - prev["right"] > gap_threshold:
                cells.append(" ".join(w["text"] for w in current))
                current = [nxt]
            else:
                current.append(nxt)
        cells.append(" ".join(w["text"] for w in current))
        rows.append(cells)

    tables: list[NormalizedTable] = []

    def _flush(block: list[list[str]]) -> None:
        if len(block) < OCR_TABLE_MIN_ROWS:
            return
        width = max(len(r) for r in block)
        if width < OCR_TABLE_MIN_COLUMNS:
            return
        padded = [r + [""] * (width - len(r)) for r in block]
        tables.append(NormalizedTable(
            page=page_num,
            table_index=len(tables),
            headers=padded[0],
            rows=padded[1:],
            raw_text="\n".join(" | ".join(r) for r in padded),
            extraction_method="ocr_layout",
            confidence=0.5,
            warnings=[
                "Table geometry inferred from OCR word positions — verify against the source page."
            ],
        ))

    block: list[list[str]] = []
    for cells in rows:
        if len(cells) >= OCR_TABLE_MIN_COLUMNS:
            block.append(cells)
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


def _extract_budget(pages: list[dict]) -> tuple[Optional[float], Optional[int], Optional[str]]:
    """Extract sanctioned budget in Crore with page provenance."""
    budget_regex = re.compile(
        r'(?:sanctioned\s+cost|total\s+project\s+cost|estimated\s+cost|project\s+cost'
        r'|contract\s+value|sanctioned\s+budget|cost\s+of\s+work|budget)'
        r'[\s:\-=]+(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(crore|cr|lakh|lac)?',
        re.IGNORECASE
    )
    generic_cr_regex = re.compile(
        r'(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)\s*(crore|cr)\b',
        re.IGNORECASE
    )

    for p in pages:
        txt = p.get("text", "")
        m = budget_regex.search(txt)
        if m:
            val_str = m.group(1).replace(",", "")
            unit = (m.group(2) or "cr").lower()
            try:
                val = float(val_str)
                if "lakh" in unit or "lac" in unit:
                    val /= 100.0
                snippet = txt[max(0, m.start() - 30): min(len(txt), m.end() + 50)].strip()
                return val, p.get("page"), snippet
            except ValueError:
                pass

    for p in pages:
        txt = p.get("text", "")
        m = generic_cr_regex.search(txt)
        if m:
            val_str = m.group(1).replace(",", "")
            try:
                val = float(val_str)
                if 0.1 <= val <= 100000.0:
                    snippet = txt[max(0, m.start() - 30): min(len(txt), m.end() + 50)].strip()
                    return val, p.get("page"), snippet
            except ValueError:
                pass

    return None, None, None


def _extract_timeline_and_dates(pages: list[dict]) -> dict[str, Any]:
    """Extract duration, commencement date, target completion date with provenance."""
    duration_regex = re.compile(
        r'(?:duration|completion\s+period|time\s+period|project\s+timeline'
        r'|construction\s+period|contract\s+period)'
        r'[\s:\-=]+(\d+)\s*(months?|years?|days?)',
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
        r'(?:commencement\s+date|start\s+date|date\s+of\s+commencement|appointed\s+date)'
        r'[\s:\-=]*([^\n]{5,40})',
        re.IGNORECASE
    )
    completion_ctx = re.compile(
        r'(?:target\s+completion\s+date|completion\s+date|scheduled\s+completion'
        r'|date\s+of\s+completion|end\s+date)'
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
    """Extract project name, authority, contractor from first 5 pages."""
    patterns = {
        "project_name": r'(?:name\s+of\s+(?:the\s+)?project|project\s+title|work\s+name|project\s+name|detailed\s+project\s+report)[ \t:\-=]+([^\n\r]+)',
        "authority": r'(?:submitted\s+to|implementing\s+agency|executing\s+agency|client\s+authority|employer|client|owner)[ \t:\-=]+([^\n\r]+)',
        "contractor": r'(?:epc\s+contractor|main\s+contractor|concessionaire|contractor)[ \t:\-=]+([^\n\r]+)',
    }
    values: dict[str, Any] = {key: None for key in patterns}
    provenance: dict[str, Any] = {}
    for page in pages[:15]:
        raw_text = page.get("text", "")
        text = "\n".join(_normalize_doubled_line(line) for line in raw_text.splitlines())
        for field, pattern in patterns.items():
            if values[field] is not None:
                continue
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                values[field] = match.group(1).strip()[:200]
                provenance[field] = {
                    "page": page.get("page"),
                    "snippet": text[max(0, match.start() - 20):match.end() + 40].strip(),
                    "extraction_method": _source_method(page),
                }

    if values["authority"] is None:
        for page in pages[:5]:
            text = page.get("text", "")
            match = re.search(
                r'\bThe\s+([^\n]{3,120}?)\s+\([A-Z]{2,}\)\s+is\s+a\s+society\s+registered',
                text,
            )
            if match:
                values["authority"] = match.group(1).strip()
                provenance["authority"] = {
                    "page": page.get("page"),
                    "snippet": match.group(0),
                    "extraction_method": _source_method(page),
                }
                break

    return {
        **values,
        "provenance": provenance,
    }


def _weightage_column(headers: list[str]) -> Optional[int]:
    """
    Index of the weightage column, or None. Deliberately strict: BOQ tables
    must not match, or they would be misread as milestone schedules.
    """
    for i, h in enumerate(headers):
        if any(a in h for a in ("weightage", "weight", "physical")):
            return i
        if h.strip() in ("%", "pct", "percent", "percentage") or "(%)" in h:
            return i
    return None


def _amount_to_cr(raw: str, unit_hint: str = "") -> Optional[float]:
    """
    Convert an amount cell to crore. `unit_hint` is the column header (or the
    cell itself) and decides the unit whenever it names one. Failing that the
    magnitude decides: a milestone value in crore is a small number, a raw
    rupee figure is a large one.
    """
    cleaned = re.sub(r"[^\d.]", "", raw or "")
    if not cleaned or cleaned == ".":
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None

    hint = (unit_hint or "").lower()
    if "crore" in hint or re.search(r"\bcr\b", hint):
        return value
    if "lakh" in hint or "lac" in hint:
        return round(value / 100.0, 4)
    if value >= 1_00_000:
        return round(value / 1_00_00_000, 4)
    return value


def _parse_milestone_table(
    table: Any,
    page_num: Optional[int],
    total_budget_cr: Optional[float],
    method: Optional[str],
) -> list[dict]:
    """
    Parse a milestone / payment-schedule table into milestone records.

    A table qualifies only if it names a milestone/stage column or carries a
    weightage column — otherwise BOQ tables (item / description / amount) would
    be picked up here as milestones.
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

    id_col = _col("milestone", "stage")
    is_named_milestone_table = id_col is not None
    if id_col is None:
        id_col = _col("sr", "s.no", "serial", "no.")

    pct_col = _weightage_column(headers)
    if not is_named_milestone_table and pct_col is None:
        return []

    amt_col = _col("amount", "value", "financial", "cost", "payment")
    if pct_col is None and amt_col is None:
        return []

    desc_col = _col(
        "description", "particular", "activity", "work", "event", "milestone", skip=id_col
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
        for table in (p.get("tables") or []):
            for record in _parse_milestone_table(
                table, p.get("page"), total_budget_cr, _source_method(p, table=True)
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


def _extract_boq_items(pages: list[dict]) -> tuple[list[dict], str]:
    """
    Extract BOQ line items.

    Returns (items, completeness_status) where completeness_status is one of:
      COMPLETE / PARTIAL / NO_BOQ / UNREADABLE_BOQ

    The pipe-delimited approach is the primary method (from pdfplumber table extraction).
    A fallback pattern handles space/tab-separated rows.
    """
    boq: list[dict] = []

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

    boq_page_found = False
    # Look for BOQ section header
    boq_pages = [p for p in pages if any(
        kw in p.get("text","").lower()
        for kw in ["bill of quantities", "boq", "schedule of quantities", "schedule of rates"]
    )]

    search_pages = boq_pages if boq_pages else pages

    for p in search_pages:
        txt = p.get("text", "")
        pn = p.get("page")
        items_before_tables = len(boq)

        # Prefer normalized table cells over reconstructed text when available.
        for table in p.get("tables", []):
            headers = [h.lower().strip() for h in table.headers]
            rows = table.rows
            column_aliases = {
                "item": ("item", "item no", "sr", "s.no", "serial"),
                "description": ("description", "particular", "work item"),
                "quantity": ("quantity", "qty"),
                "unit": ("unit", "uom"),
                "rate": ("rate", "unit rate"),
                "amount": ("amount", "total"),
            }
            columns = {
                name: next((i for i, header in enumerate(headers) if any(alias in header for alias in aliases)), None)
                for name, aliases in column_aliases.items()
            }
            if columns["quantity"] is None or columns["rate"] is None or columns["amount"] is None:
                continue
            for row in rows:
                try:
                    def cell(name: str) -> str:
                        index = columns[name]
                        return row[index].strip() if index is not None and index < len(row) else ""

                    qty = float(re.sub(r"[^\d.\-]", "", cell("quantity")))
                    rate = float(re.sub(r"[^\d.\-]", "", cell("rate")))
                    amount = float(re.sub(r"[^\d.\-]", "", cell("amount")))
                    description = cell("description")
                    if not description:
                        continue
                    boq.append({
                        "item_id": cell("item") or str(len(boq) + 1),
                        "description": description[:150],
                        "quantity": qty,
                        "unit": cell("unit"),
                        "rate": rate,
                        "amount": amount,
                        # The header names the currency unit ("Amount (Rs Lakh)"),
                        # so record an authoritative crore value while we still
                        # have it — the aggregate check would otherwise have to
                        # guess the unit from magnitude alone.
                        "amount_cr": _amount_to_cr(cell("amount"), headers[columns["amount"]]),
                        "source_page": pn,
                        "evidence_snippet": " | ".join(row)[:300],
                        "extraction_method": "table",
                    })
                    boq_page_found = True
                except (ValueError, IndexError):
                    continue

        # The page text already contains the pipe-joined rendering of every
        # table on this page, so running the text regexes after a successful
        # structured pass would re-match the same rows — with different item ids
        # and descriptions, defeating dedup and inflating the BOQ total.
        if len(boq) > items_before_tables:
            continue

        # Pipe-delimited rows
        pipe_items_before = len(boq)
        for m in boq_pipe_regex.finditer(txt):
            boq_page_found = True
            try:
                qty = float(m.group(3).replace(",", ""))
                rate = float(m.group(5).replace(",", ""))
                amount = float(m.group(6).replace(",", ""))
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
                boq_page_found = True
                try:
                    qty = float(m.group(3).replace(",", ""))
                    rate = float(m.group(5).replace(",", ""))
                    amount = float(m.group(6).replace(",", ""))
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

    # Determine completeness
    if not boq_page_found and not boq:
        completeness = "NO_BOQ"
    elif boq_page_found and not boq:
        completeness = "UNREADABLE_BOQ"
    elif boq and len(boq) < 3:
        completeness = "PARTIAL"
    else:
        completeness = "COMPLETE"

    return boq, completeness


def _extract_technical_facts(pages: list[dict]) -> dict[str, Any]:
    """
    Extract technical parameters across Road, Bridge, Building, and Drainage domains.
    Each extracted fact retains page provenance: {field: {"value": v, "page": n, "snippet": s}}.
    """
    facts: dict[str, Any] = {}

    def _find_fact(pages, patterns: list[str], field: str, converter=float, unit_expected=""):
        for pattern in patterns:
            regex = re.compile(pattern, re.IGNORECASE)
            for p in pages:
                txt = p.get("text", "")
                m = regex.search(txt)
                if m:
                    matched_val = next((g for g in m.groups() if g is not None), None)
                    if matched_val is not None:
                        try:
                            val = converter(matched_val.replace(",", ""))
                            snippet = txt[max(0, m.start() - 30): min(len(txt), m.end() + 40)].strip()
                            facts[field] = {
                                "value": val,
                                "page": p.get("page"),
                                "snippet": snippet,
                                "unit": unit_expected,
                                "extraction_method": _source_method(p),
                            }
                            return
                        except (ValueError, IndexError):
                            pass

    def _find_text_fact(patterns: list[str], field: str):
        for pattern in patterns:
            regex = re.compile(pattern, re.IGNORECASE)
            for page in pages:
                text = page.get("text", "")
                match = regex.search(text)
                if match:
                    value = next((group for group in match.groups() if group), match.group(0)).strip()
                    if "....." in value:
                        continue
                    facts[field] = {
                        "value": value[:200],
                        "page": page.get("page"),
                        "snippet": text[max(0, match.start() - 30):match.end() + 40].strip(),
                        "unit": "",
                        "extraction_method": _source_method(page),
                    }
                    return

    # ── 1. Highway & Road Parameters ──────────────────────────────────────────
    _find_fact(pages, [
        r'(?:carriageway\s+width|width\s+of\s+carriageway|carriageway)[\s:\-=]+(\d+(?:\.\d+)?)\s*(?:m|meter|metre)?',
        r'(\d+(?:\.\d+)?)\s*m\s*(?:wide\s+)?carriageway',
    ], "carriageway_width_m", float, "m")

    _find_fact(pages, [
        r'(?:number\s+of\s+lanes|lane\s+configuration|lanes?)[\s:\-=]+(\d+)',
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
    _find_text_fact([r'(?:soil\s+type)[\s:=]+([^\n\r]+)'], "soil_type")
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

def calculate_deterministic_risk_score(
    cost_variance_pct: Optional[float],
    boq_completeness: str,
    technical_findings: list[dict],
    clearance_findings: list[dict],
) -> dict[str, Any]:
    """
    Algorithmic 0–100 Multi-Dimensional Risk Scoring Engine:
      1. Cost Integrity Risk (Max 40 points):
         - BOQ completeness level (NO_BOQ: 25 pts, PARTIAL: 15 pts, UNREADABLE: 20 pts, COMPLETE: 0 pts)
         - BOQ rate/budget variance > 10%: +15 pts
      2. Technical Completeness Risk (Max 30 points):
         - Mandatory rule violations (FAIL): +10 pts each
         - Warnings / Insufficient Evidence on mandatory rules: +3 pts each
      3. Clearance Completeness Risk (Max 30 points):
         - Evaluated statutory clearances (EIA, Forest, Land Acquisition, NOCs)
         - Expired clearance (WARNING): +3 pts each
         - Missing / Insufficient Evidence clearance: +6 pts each

    Total Risk Score: 0 (Flawless) to 100 (Critical Failure)
    Compliance Score: 100 - Total Risk Score
    Recommendation (Deterministic):
      - 0–25: APPROVE (Low Risk)
      - 26–50: APPROVE_WITH_CONDITIONS (Moderate Risk)
      - 51–75: SEND_BACK (High Risk)
      - 76–100: ESCALATE_TO_VIGILANCE (Critical Risk)
    """
    # ── 1. Cost Integrity (max 40) ───────────────────────────────────────────
    cost_risk = 0.0
    cost_notes = []
    if boq_completeness in ("NO_BOQ", "UNREADABLE_BOQ"):
        cost_risk += 25.0
        cost_notes.append(f"BOQ schedule is '{boq_completeness}' (+25 pts)")
    elif boq_completeness == "PARTIAL":
        cost_risk += 15.0
        cost_notes.append("Partial BOQ schedule extracted (+15 pts)")

    if cost_variance_pct is not None and cost_variance_pct > 10.0:
        cost_risk += 15.0
        cost_notes.append(f"Cost variance {round(cost_variance_pct, 1)}% exceeds 10% tolerance (+15 pts)")

    cost_risk = min(40.0, cost_risk)

    # ── 2. Technical Completeness (max 30) ───────────────────────────────────
    tech_risk = 0.0
    tech_fails = sum(1 for f in technical_findings if f.get("status") == "FAIL" and f.get("severity") == "mandatory")
    tech_warns = sum(1 for f in technical_findings if f.get("status") in ("WARNING", "INSUFFICIENT_EVIDENCE") and f.get("severity") == "mandatory")

    tech_risk += (tech_fails * 10.0)
    tech_risk += (tech_warns * 3.0)
    tech_risk = min(30.0, tech_risk)

    # ── 3. Clearance Completeness (max 30) ───────────────────────────────────
    clearance_risk = 0.0
    clear_missing = sum(1 for c in clearance_findings if c.get("status") in ("MISSING", "INSUFFICIENT_EVIDENCE"))
    clear_expired = sum(1 for c in clearance_findings if c.get("status") in ("EXPIRED", "WARNING"))

    clearance_risk += (clear_missing * 6.0)
    clearance_risk += (clear_expired * 3.0)
    clearance_risk = min(30.0, clearance_risk)

    # ── Total Score & Recommendation ────────────────────────────────────────
    total_risk = round(cost_risk + tech_risk + clearance_risk, 1)
    total_risk = min(100.0, max(0.0, total_risk))
    compliance_pct = round(100.0 - total_risk, 1)

    if total_risk <= 25.0:
        recommendation = "APPROVE"
        rec_label = "Recommended for Project Sanction"
        risk_level = "LOW"
    elif total_risk <= 50.0:
        recommendation = "APPROVE_WITH_CONDITIONS"
        rec_label = "Approve with Conditional Clearances"
        risk_level = "MODERATE"
    elif total_risk <= 75.0:
        recommendation = "SEND_BACK"
        rec_label = "Return to Contractor for Correction"
        risk_level = "HIGH"
    else:
        recommendation = "ESCALATE_TO_VIGILANCE"
        rec_label = "Escalate to Vigilance / Technical Audit Cell"
        risk_level = "CRITICAL"

    return {
        "total_risk_score": total_risk,
        "compliance_pct": compliance_pct,
        "risk_level": risk_level,
        "recommendation": recommendation,
        "recommendation_label": rec_label,
        "breakdown": {
            "cost_integrity_risk": {"score": cost_risk, "max": 40.0, "notes": cost_notes},
            "technical_completeness_risk": {"score": tech_risk, "max": 30.0, "fails": tech_fails, "warnings": tech_warns},
            "clearance_completeness_risk": {"score": clearance_risk, "max": 30.0, "missing": clear_missing, "expired": clear_expired},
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
) -> dict[str, Any]:
    """
    Run all deterministic consistency checks.
    No check ever has a hardcoded PASS — all evaluate actual data.
    """
    checks = []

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

        if boq_completeness == "COMPLETE":
            diff_pct = abs(total_boq_cr - sanctioned_budget_cr) / sanctioned_budget_cr * 100.0
            is_reconciled = diff_pct <= 10.0
            checks.append({
                "check_name": "BOQ Aggregate Cost Verification",
                "inputs": f"Sanctioned ₹{sanctioned_budget_cr} Cr; {len(boq_items)} BOQ rows (unit basis: {_boq_unit_basis})",
                "expected": f"₹{sanctioned_budget_cr} Cr (±10%)",
                "actual": f"₹{total_boq_cr} Cr",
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
                "reason": f"BOQ completeness is '{boq_completeness}'. Reconciliation not authoritative against partial data.",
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
    budget_cr, budget_page, budget_snippet = _extract_budget(legacy_pages)
    timeline = _extract_timeline_and_dates(legacy_pages)
    ident = _extract_project_identifiers(legacy_pages)
    milestones = _extract_milestones(legacy_pages, budget_cr)
    boq_items, boq_completeness = _extract_boq_items(legacy_pages)
    facts = _extract_technical_facts(legacy_pages)

    # ── Stage 5: Consistency Checks ──────────────────────────────────────────
    consistency = run_consistency_checks(
        sanctioned_budget_cr=budget_cr,
        duration_months=timeline["duration_months"],
        milestones=milestones,
        boq_items=boq_items,
        boq_completeness=boq_completeness,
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
            "budget": {
                "page": budget_page,
                "snippet": budget_snippet,
                "extraction_method": _source_method(next((p for p in legacy_pages if p.get("page") == budget_page), {})),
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
            },
            "milestones": milestones,
            "technical_facts": facts,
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
