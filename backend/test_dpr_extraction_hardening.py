"""
test_dpr_extraction_hardening.py
================================
Regression tests for the DPR extraction defects found by running the engine
against real 281-page and 716-page DPRs rather than synthetic fixtures.

Each group pins a specific failure that reached the baseline:

  A. Money units      "Rs. 80,00,000" was normalized to ₹8,000,000 crore
  B. Milestones       a pipe-hanger weight table and a roadside census were
                      published as the project's milestone schedule
  C. BOQ              0 items extracted from 598 table pages; "NO_BOQ" reported
                      for a document naming its BOQ on 28 pages
  D. Technical facts  "bridges with additional two lane: 5 Nos." → lanes=5
  E. Diagram OCR      text was OCR'd, counted, and then never read
  F. Risk scoring     missing evidence scored as failure — every real DPR
                      escalated to vigilance
  G. OCR tables       per-line splitting gave each row its own column count
"""

from __future__ import annotations

import pytest

from dpr_engine import (
    MoneyUnit,
    parse_inr,
    _amount_to_cr,
    _extract_budget,
    _extract_budget_detailed,
    _extract_boq_items,
    _extract_milestones,
    _extract_technical_facts,
    _resolve_boq_header,
    _weightage_column,
    _tables_from_ocr_data,
    extract_facts_from_diagrams,
    merge_diagram_facts,
    calculate_deterministic_risk_score,
    classify_document,
    _ocr_language,
    _missing_ocr_languages,
    OCR_LANGUAGES_PREFERRED,
)
from dpr_document import (
    NormalizedTable,
    ProcessedDocument,
    ProcessedPage,
    DocumentMetadata,
    PageStatus,
)


def _pages(content: dict[int, str]) -> list[dict]:
    return [{"page": n, "text": t} for n, t in sorted(content.items())]


def _table(headers: list[str], rows: list[list[str]], page: int = 1) -> NormalizedTable:
    return NormalizedTable(
        page=page,
        table_index=0,
        headers=headers,
        rows=rows,
        raw_text="\n".join(" | ".join(r) for r in [headers] + rows),
        extraction_method="pdfplumber_table",
    )


def _pages_with_tables(page: int, text: str, tables: list[NormalizedTable]) -> list[dict]:
    return [{"page": page, "text": text, "tables": tables}]


# ══════════════════════════════════════════════════════════════════════════════
# GROUP A: Money normalization — RAW → UNIT → NORMALIZED INR → CANONICAL Cr
# ══════════════════════════════════════════════════════════════════════════════

class TestMoneyNormalization:

    @pytest.mark.parametrize("text,expected_cr", [
        ("Sanctioned Cost: Rs. 50 lakh", 0.5),
        ("Sanctioned Cost: Rs. 75 lakh", 0.75),
        ("Sanctioned Cost: Rs. 0.8 crore", 0.8),
        ("Sanctioned Cost: Rs. 80 lakh", 0.8),
        ("Sanctioned Cost: Rs. 80,00,000", 0.8),
        ("Sanctioned Cost: Rs. 8,000,000", 0.8),
        ("Sanctioned Cost: Rs. 80 crore", 80.0),
        ("Sanctioned Cost: Rs. 1,247.85 Crore", 1247.85),
    ])
    def test_A1_sub_crore_values_are_not_read_as_crore(self, text, expected_cr):
        """The exact discrimination the parser has to make (spec Part E)."""
        value, page, snippet = _extract_budget(_pages({1: text}))
        assert value == pytest.approx(expected_cr, rel=1e-6), \
            f"{text!r} normalized to {value} Cr, expected {expected_cr} Cr"
        assert page == 1
        assert snippet

    def test_A2_plain_rupee_figure_is_not_multiplied_by_a_crore(self):
        """
        The original defect: an unlabelled rupee amount defaulted to crore, so
        ₹80 lakh was recorded as ₹8,000,000 crore — a 10^7 error on the number
        the project is sanctioned against.
        """
        value, _, _ = _extract_budget(_pages({1: "Sanctioned Cost: Rs. 80,00,000"}))
        assert value == pytest.approx(0.8)
        assert value < 1.0

    def test_A3_digit_grouping_outranks_a_crore_word_in_the_sentence(self):
        """'Rs. 45,00,00,000 (Rupees Forty Five Crore)' is ₹45 Cr, not ₹45 Cr × 10^7."""
        value, _, _ = _extract_budget(
            _pages({1: "Estimated Cost: Rs. 45,00,00,000 (Rupees Forty Five Crore)"})
        )
        assert value == pytest.approx(45.0)

    def test_A4_unlabelled_bare_number_is_unresolved_not_guessed(self):
        """
        No unit anywhere → the value is NOT converted. Refusing to answer is
        the correct behaviour; inventing a crore figure is what caused the bug.
        """
        detail = _extract_budget_detailed(_pages({1: "Total Project Cost: 102.62"}))
        assert detail["value_cr"] is None
        assert detail["unit"] == MoneyUnit.UNKNOWN
        assert detail["unresolved_candidates"], "the candidate should still be reported"
        assert detail["unresolved_candidates"][0]["value"] == pytest.approx(102.62)
        assert "unit" in detail["reason"].lower()

    def test_A5_unit_declared_in_the_table_title_is_applied(self):
        """Cost abstracts state the unit once, in the heading, not on each line."""
        detail = _extract_budget_detailed(_pages({14: (
            "ABSTRACT OF COST (Amount in Rs. Lakh)\n"
            "6 GST ON MSOR & DSR@12% 9.72\n"
            "7 TOTAL PROJECT COST 102.62\n"
        )}))
        assert detail["value_cr"] == pytest.approx(1.0262, rel=1e-3)
        assert detail["unit"] == MoneyUnit.LAKH
        assert detail["page"] == 14

    def test_A6_every_field_carries_the_full_normalization_trail(self):
        """Spec Part E: raw_value, unit, normalized_value, source_page, evidence."""
        detail = _extract_budget_detailed(_pages({3: "Sanctioned Cost: Rs. 250 Crore"}))
        assert detail["raw_value"] is not None
        assert detail["unit"] == MoneyUnit.CRORE
        assert detail["normalized_inr"] == pytest.approx(250 * 1_00_00_000)
        assert detail["value_cr"] == pytest.approx(250.0)
        assert detail["page"] == 3
        assert detail["snippet"]
        assert detail["basis"] == "explicit_unit_word"

    @pytest.mark.parametrize("raw,hint,expected", [
        ("50", "Amount (Rs. Lakh)", 0.5),
        ("50", "Amount (Cr)", 50.0),
        ("80,00,000", "", 0.8),
        ("8,000,000", "", 0.8),
        ("1,247.85", "Rs. Crore", 1247.85),
    ])
    def test_A7_column_header_decides_the_unit(self, raw, hint, expected):
        assert _amount_to_cr(raw, hint) == pytest.approx(expected)

    def test_A8_unlabelled_table_cell_returns_none_not_crore(self):
        """A lakh-denominated column with an unlabelled header was 100x too big."""
        assert _amount_to_cr("50", "") is None

    def test_A9_parse_inr_reports_how_the_unit_was_decided(self):
        assert parse_inr("50", "Rs. Lakh")["basis"] == "explicit_unit_word"
        assert parse_inr("80,00,000")["basis"] == "indian_digit_grouping"
        assert parse_inr("8,000,000")["basis"] == "western_digit_grouping"
        assert parse_inr("250000")["basis"] == "magnitude"
        assert parse_inr("50")["basis"] == "no_unit_marker"
        assert parse_inr("not a number") is None

    def test_A10_rupee_prefix_period_is_not_absorbed_into_the_number(self):
        """'Rs. 50' must parse as 50, never as 0.50."""
        assert parse_inr("Rs. 50", "lakh")["value"] == pytest.approx(50.0)


# ══════════════════════════════════════════════════════════════════════════════
# GROUP B: Milestones require positive evidence of being a milestone schedule
# ══════════════════════════════════════════════════════════════════════════════

class TestMilestonePositiveEvidence:

    def test_B1_pipe_hanger_weight_table_is_not_a_milestone_schedule(self):
        """
        Real regression (Dpr3 p.147). Headers carrying "Weight of pipe + fluid"
        matched the old bare-substring weightage test, and pipe diameters were
        published as the project's milestones.
        """
        table = _table(
            ["Pipe Size", "Weight of pipe + fluid", "Weight of pipe + fluid per Rmt",
             "Spacings (pipe + fluid + insulation)", "Wire Hanger (SWL kgs)"],
            [["12-32", "11.73", "14", "1.5", "45"],
             ["40-65", "11.73", "14", "2", "45"],
             ["80-125", "34.73", "41.67", "2", "90"]],
            page=147,
        )
        pages = _pages_with_tables(147, "PIPE HANGER SUPPORT SCHEDULE", [table])
        assert _extract_milestones(pages, total_budget_cr=102.62) == []

    def test_B2_socio_economic_survey_table_is_not_a_milestone_schedule(self):
        """Real regression (Dpr4 p.72): Temple / Mosque / Waiting Shade at 398.8%."""
        table = _table(
            ["Sl. No.", "Type of Properties", "Number", "Percentage"],
            [["1", "Temple", "13", "39.4%"],
             ["2", "Mosque", "2", "6.1%"],
             ["3", "Waiting Shade", "11", "33.3%"]],
            page=72,
        )
        pages = _pages_with_tables(72, "TYPE OF AFFECTED PROPERTIES ALONG THE CORRIDOR", [table])
        assert _extract_milestones(pages, total_budget_cr=3.2) == []

    def test_B3_percentage_column_alone_is_not_weightage(self):
        assert _weightage_column(["sl. no", "type of occupation", "percentage"],
                                 allow_bare_percent=False) is None
        assert _weightage_column(["pipe size", "weight of pipe + fluid"]) is None
        assert _weightage_column(["milestone", "physical weightage (%)"]) == 1

    def test_B4_genuine_milestone_table_is_still_extracted(self):
        """The gate must not cost us real schedules."""
        table = _table(
            ["Milestone", "Description", "Physical Weightage (%)", "Amount (Rs. Crore)"],
            [["1", "Site mobilisation", "20", "200"],
             ["2", "Earthwork completion", "30", "300"],
             ["3", "Pavement works", "50", "500"]],
            page=12,
        )
        pages = _pages_with_tables(12, "MILESTONE PAYMENT SCHEDULE", [table])
        milestones = _extract_milestones(pages, total_budget_cr=1000.0)
        assert len(milestones) == 3
        assert milestones[0]["physical_weightage_pct"] == pytest.approx(20.0)
        assert milestones[0]["financial_value_cr"] == pytest.approx(200.0)
        assert milestones[0]["source_page"] == 12
        assert milestones[0]["evidence_snippet"]

    def test_B5_weightages_totalling_over_100pct_are_rejected_wholesale(self):
        """
        Physical weightage apportions one project. A table totalling 398% is
        measuring something else — publish nothing rather than a false promise.
        """
        table = _table(
            ["Milestone", "Activity", "Weightage (%)"],
            [["1", "A", "150"], ["2", "B", "150"], ["3", "C", "150"]],
            page=5,
        )
        pages = _pages_with_tables(5, "MILESTONE SCHEDULE", [table])
        assert _extract_milestones(pages, total_budget_cr=100.0) == []

    def test_B6_bare_percentage_accepted_only_with_context_and_money(self):
        """A '%'-only column needs milestone context AND a money column."""
        table = _table(
            ["Stage", "Work", "Percentage", "Amount (Rs. Crore)"],
            [["1", "Foundation", "40", "40"], ["2", "Superstructure", "60", "60"]],
            page=9,
        )
        with_context = _extract_milestones(
            _pages_with_tables(9, "PAYMENT SCHEDULE FOR THE WORK", [table]), 100.0
        )
        assert len(with_context) == 2


# ══════════════════════════════════════════════════════════════════════════════
# GROUP C: BOQ — find the schedule, and say honestly when you cannot read it
# ══════════════════════════════════════════════════════════════════════════════

class TestBOQExtraction:

    def test_C1_header_on_the_second_row_is_resolved(self):
        """Real BOQ tables open with a merged title row."""
        table = _table(
            ["BILL OF QUANTITIES — PACKAGE II", "", "", "", ""],
            [["Sl. no", "Description", "Quantity", "Rate In (Rs.)", "Amount"],
             ["1", "Earthwork in excavation", "1000", "150", "150000"]],
        )
        headers, rows = _resolve_boq_header(table)
        assert "description" in headers
        assert any("quantity" in h for h in headers)
        assert rows and rows[0][1] == "Earthwork in excavation"

    def test_C2_multiline_header_cells_are_flattened(self):
        """pdfplumber returns 'Rate In\\n(Rs.)' — the newline broke alias matching."""
        table = _table(
            ["Sl. no", "Particulars", "Unit", "Rate In\n(Rs.)", "Approx.\nQuantity", "Total Cost In"],
            [["1", "Tree plantation", "nos", "500", "100", "50000"],
             ["2", "Noise barrier", "rm", "2000", "50", "100000"],
             ["3", "Silt fencing", "rm", "300", "200", "60000"]],
            page=570,
        )
        items, completeness = _extract_boq_items(
            _pages_with_tables(570, "ENVIRONMENTAL MANAGEMENT BUDGET", [table])
        )
        assert len(items) == 3, f"expected 3 BOQ rows, got {len(items)}"
        assert items[0]["description"] == "Tree plantation"
        assert items[0]["quantity"] == pytest.approx(100.0)
        assert items[0]["rate"] == pytest.approx(500.0)
        assert items[0]["source_page"] == 570
        assert completeness == "COMPLETE"

    def test_C3_boq_is_found_away_from_the_pages_that_name_it(self):
        """
        The old prefilter searched only pages containing the words 'bill of
        quantities', so the one parseable rate schedule in a 716-page DPR —
        sitting 400 pages from the narrative that references it — was never
        even looked at.
        """
        boq_table = _table(
            ["Sl. no", "Description", "Unit", "Rate", "Quantity", "Amount"],
            [["1", "Earthwork", "cum", "150", "1000", "150000"],
             ["2", "GSB layer", "sqm", "600", "500", "300000"],
             ["3", "Wet mix macadam", "cum", "1200", "250", "300000"]],
            page=570,
        )
        pages = [
            {"page": 134, "text": "Compensation is computed as per the schedule of rates (SoR).", "tables": []},
            {"page": 570, "text": "ANNEXURE 7 — RATE SCHEDULE", "tables": [boq_table]},
        ]
        items, completeness = _extract_boq_items(pages)
        assert len(items) == 3
        assert {i["source_page"] for i in items} == {570}
        assert completeness == "COMPLETE"

    def test_C4_unreadable_boq_is_not_reported_as_no_boq(self):
        """
        NO_BOQ asserts the document HAS no bill of quantities. Saying that about
        a DPR that names its BOQ on 28 pages sends the authority after the
        contractor when the real problem is the scanner.
        """
        pages = _pages({
            37: "Refer to the BILL OF QUANTITIES annexed to this report.",
            88: "The Bill of Quantities has been prepared as per MoRTH SoR.",
        })
        items, completeness = _extract_boq_items(pages)
        assert items == []
        assert completeness == "UNREADABLE_BOQ"

    def test_C5_no_boq_when_the_document_never_mentions_one(self):
        items, completeness = _extract_boq_items(
            _pages({1: "Project identity and location details only."})
        )
        assert items == []
        assert completeness == "NO_BOQ"

    def test_C6_ventilation_schedule_is_not_mistaken_for_a_boq(self):
        """
        Real regression (Dpr3 p.107). 285 CFM x 10 air changes = 2850 satisfies
        qty x rate = amount perfectly, and 63 toilet-extract rows were published
        as the bill of quantities. Content inference needs a money signal.
        """
        table = _table(
            ["Sl", "Area", "Volume", "Air Changes", "CFM"],
            [["1", "Male Toilet", "285", "10", "2850"],
             ["2", "Driver Room", "365", "10", "3650"],
             ["3", "Pantry", "150", "10", "1500"]],
            page=107,
        )
        items, completeness = _extract_boq_items(
            _pages_with_tables(107, "VENTILATION SCHEDULE — AIR CHANGE CALCULATIONS", [table])
        )
        assert items == [], f"ventilation rows leaked into the BOQ: {items[:2]}"
        assert completeness == "NO_BOQ"

    def test_C8_land_acquisition_schedule_is_not_a_boq(self):
        """
        Real regression (Dpr4 p.227). A compensation table — village, chainage,
        area in hectares, rate, cost — is priced but measures no work. Counting
        its 12 rows as the BOQ produced a reconciliation FAIL against the
        ₹901.76 Cr budget and a defect score for a clean document.
        """
        table = _table(
            ["Sl", "Village", "District", "Start Ch.", "End Ch.", "Area", "Rate", "Cost (Rs. Cr)"],
            [["18", "Bhatipetla", "Dhubri", "21.905", "23.950", "0.337", "3.260", "2.84"],
             ["26", "Barundanga", "Dhubri", "30.950", "32.625", "1.601", "2.890", "4.07"],
             ["31", "Salkocha", "Dhubri", "40.100", "41.200", "0.900", "3.000", "2.70"]],
            page=227,
        )
        items, _ = _extract_boq_items(
            _pages_with_tables(227, "LAND ACQUISITION AND COMPENSATION SCHEDULE", [table])
        )
        assert items == [], f"land compensation rows leaked into the BOQ: {items[:1]}"

    def test_C7_boq_rows_carry_the_money_normalization_trail(self):
        table = _table(
            ["Item", "Description", "Quantity", "Unit", "Rate", "Amount (Rs. Lakh)"],
            [["1", "Earthwork", "1000", "cum", "150", "1.5"],
             ["2", "GSB", "500", "sqm", "600", "3.0"],
             ["3", "WMM", "250", "cum", "1200", "3.0"]],
            page=40,
        )
        items, _ = _extract_boq_items(_pages_with_tables(40, "BILL OF QUANTITIES", [table]))
        assert len(items) == 3
        assert items[0]["amount_unit"] == MoneyUnit.LAKH
        assert items[0]["amount_cr"] == pytest.approx(0.015)
        assert items[0]["amount_unit_basis"] == "explicit_unit_word"


# ══════════════════════════════════════════════════════════════════════════════
# GROUP D: Technical facts must be plausible, relevant, and honest about doubt
# ══════════════════════════════════════════════════════════════════════════════

class TestTechnicalFactValidation:

    def test_D1_bridge_count_is_not_read_as_a_lane_count(self):
        """Real regression (Dpr4 p.21): 'additional two lane: 5 Nos.' → lanes=5."""
        facts = _extract_technical_facts(
            _pages({21: "Widening of minor bridges with additional two lane: 5 Nos."}),
            project_type="road",
        )
        assert facts.get("lanes") is None

    def test_D2_real_lane_count_still_extracted(self):
        facts = _extract_technical_facts(_pages({2: "Number of Lanes: 4"}), project_type="road")
        assert facts["lanes"]["value"] == 4
        assert facts["lanes"]["page"] == 2

    def test_D3_implausible_value_is_rejected(self):
        """A 900-lane road is a regex hitting some other number."""
        facts = _extract_technical_facts(
            _pages({1: "Number of Lanes: 900"}), project_type="road"
        )
        assert facts.get("lanes") is None

    def test_D4_building_fields_are_not_harvested_from_a_road_dpr(self):
        """Real regression (Dpr4): built_up_area_sqm = 24.5 on a highway."""
        text = "Built up area: 24.5 sqm of toll plaza office. Design Speed: 100 kmph"
        road = _extract_technical_facts(_pages({5: text}), project_type="road")
        assert road.get("built_up_area_sqm") is None
        assert road["design_speed_kmph"]["value"] == 100

        building = _extract_technical_facts(_pages({5: text}), project_type="building")
        assert building.get("built_up_area_sqm") is not None

    def test_D5_a_stated_range_is_flagged_not_silently_halved(self):
        """Real regression: 'Total Formation Width: 4.70 – 9.00m' → road_width 4.7."""
        facts = _extract_technical_facts(
            _pages({8: "Total Formation Width: 4.70 – 9.00m along the corridor"}),
            project_type="road",
        )
        width = facts.get("road_width_m")
        assert width is not None
        assert width.get("ambiguous") is True
        assert width.get("value_range") == [pytest.approx(4.70), pytest.approx(9.00)]

    def test_D6_survey_instruction_is_not_a_soil_type(self):
        """Real regression: soil_type = '@ every 500m or change of feature...'."""
        facts = _extract_technical_facts(
            _pages({30: "Soil type: @ every 500m or change of feature whichever is earlier"}),
        )
        assert facts.get("soil_type") is None

    def test_D7_real_soil_type_still_extracted(self):
        facts = _extract_technical_facts(_pages({17: "Soil type=Medium"}))
        assert facts["soil_type"]["value"].lower().startswith("medium")

    def test_D8_sentence_fragments_are_rejected_as_specifications(self):
        """'Pavement design has been done for flexible and rigid pavement...'"""
        facts = _extract_technical_facts(
            _pages({4: "Pavement design has been done for flexible pavement as per IRC:37"}),
            project_type="road",
        )
        assert facts.get("pavement_design") is None

    def test_D9_conflicting_values_are_marked_ambiguous(self):
        facts = _extract_technical_facts(
            _pages({
                3: "Design Speed: 100 kmph",
                80: "Design Speed: 60 kmph",
            }),
            project_type="road",
        )
        speed = facts["design_speed_kmph"]
        assert speed["value"] == 100
        assert speed.get("ambiguous") is True
        assert speed["alternatives"][0]["value"] == 60
        assert speed["alternatives"][0]["page"] == 80

    def test_D10_no_project_type_extracts_every_domain(self):
        """Multi-sector callers (and the existing suite) must be unaffected."""
        facts = _extract_technical_facts(_pages({
            1: "Building Height: 24.5 m\nBridge Span: 45.0 m\nDesign Speed: 80 kmph",
        }))
        assert facts["building_height_m"]["value"] == 24.5
        assert facts["bridge_span_m"]["value"] == 45.0
        assert facts["design_speed_kmph"]["value"] == 80


# ══════════════════════════════════════════════════════════════════════════════
# GROUP E: Diagram OCR text participates in extraction, with its own provenance
# ══════════════════════════════════════════════════════════════════════════════

class TestDiagramOCRParticipation:

    def test_E1_facts_are_recovered_from_diagram_text(self):
        pages = [{
            "page": 46,
            "text": "TYPICAL CROSS SECTION — refer drawing",
            "diagram_text": "DESIGN SPEED 80 KMPH\nCARRIAGEWAY WIDTH: 7.5 m",
        }]
        facts = extract_facts_from_diagrams(pages, project_type="road")
        assert facts["design_speed_kmph"]["value"] == 80
        assert facts["design_speed_kmph"]["page"] == 46
        assert facts["design_speed_kmph"]["extraction_method"] == "OCR_DIAGRAM"
        assert facts["design_speed_kmph"]["snippet"]

    def test_E2_diagram_facts_only_fill_gaps(self):
        """Native text outranks a drawing callout — precedence must hold."""
        facts = {"design_speed_kmph": {"value": 100, "page": 12, "extraction_method": "native_text"}}
        diagram = {"design_speed_kmph": {"value": 80, "page": 46, "extraction_method": "OCR_DIAGRAM"},
                   "cbr_pct": {"value": 8.0, "page": 46, "extraction_method": "OCR_DIAGRAM"}}
        merged, filled = merge_diagram_facts(facts, diagram)
        assert merged["design_speed_kmph"]["value"] == 100
        assert merged["cbr_pct"]["value"] == 8.0
        assert filled == ["cbr_pct"]

    def test_E3_drawing_contradicting_the_text_is_surfaced_not_hidden(self):
        facts = {"design_speed_kmph": {"value": 100, "page": 12, "extraction_method": "native_text"}}
        diagram = {"design_speed_kmph": {"value": 80, "page": 46, "extraction_method": "OCR_DIAGRAM"}}
        merged, _ = merge_diagram_facts(facts, diagram)
        assert merged["design_speed_kmph"]["ambiguous"] is True
        assert merged["design_speed_kmph"]["alternatives"][0]["value"] == 80
        assert merged["design_speed_kmph"]["alternatives"][0]["extraction_method"] == "OCR_DIAGRAM"

    def test_E4_no_diagram_text_is_a_clean_no_op(self):
        assert extract_facts_from_diagrams([{"page": 1, "text": "body text"}]) == {}


# ══════════════════════════════════════════════════════════════════════════════
# GROUP F: Missing evidence is not a defect (governance invariant, spec Part J)
# ══════════════════════════════════════════════════════════════════════════════

class TestEvidenceVersusDefect:

    def test_F1_unreadable_dpr_is_insufficient_evidence_not_critical(self):
        """
        Both real DPRs previously scored 85/100 CRITICAL 'escalate to vigilance'
        with zero contradictions found — purely for being hard to read.
        """
        result = calculate_deterministic_risk_score(
            cost_variance_pct=None,
            boq_completeness="UNREADABLE_BOQ",
            technical_findings=[{"status": "INSUFFICIENT_EVIDENCE", "severity": "mandatory"}] * 60,
            clearance_findings=[{"status": "INSUFFICIENT_EVIDENCE", "severity": "mandatory"}] * 5,
        )
        assert result["defect_score"] == 0.0
        assert result["recommendation"] == "INSUFFICIENT_EVIDENCE"
        assert result["risk_level"] != "CRITICAL"

    def test_F2_real_defects_still_escalate(self):
        """The fix must not make Atlas toothless."""
        result = calculate_deterministic_risk_score(
            cost_variance_pct=40.0,
            boq_completeness="COMPLETE",
            technical_findings=[{"status": "FAIL", "severity": "mandatory"}] * 4,
            clearance_findings=[{"status": "MISSING", "severity": "mandatory"}] * 2,
        )
        assert result["defect_score"] >= 76.0
        assert result["recommendation"] == "ESCALATE_TO_VIGILANCE"

    def test_F3_coverage_is_reported_separately_from_defects(self):
        result = calculate_deterministic_risk_score(
            cost_variance_pct=None,
            boq_completeness="COMPLETE",
            technical_findings=[
                {"status": "PASS", "severity": "mandatory"},
                {"status": "INSUFFICIENT_EVIDENCE", "severity": "mandatory"},
            ],
            clearance_findings=[{"status": "PRESENT", "severity": "mandatory"}],
        )
        # 3 of 4 slots read (1 PASS + 1 PRESENT + BOQ), 1 unread.
        assert result["evidence_coverage_pct"] == pytest.approx(75.0)
        assert result["assessability"] == "ASSESSABLE"
        assert result["breakdown"]["technical_defects"]["uncovered"] == 1
        assert result["defect_score"] == 0.0

    def test_F4_not_applicable_rules_do_not_dilute_coverage(self):
        result = calculate_deterministic_risk_score(
            cost_variance_pct=None,
            boq_completeness="COMPLETE",
            technical_findings=(
                [{"status": "PASS", "severity": "mandatory"}]
                + [{"status": "NOT_APPLICABLE", "severity": "mandatory"}] * 50
            ),
            clearance_findings=[],
        )
        assert result["evidence_coverage_pct"] == pytest.approx(100.0)


# ══════════════════════════════════════════════════════════════════════════════
# GROUP G: OCR table recovery and multilingual OCR configuration
# ══════════════════════════════════════════════════════════════════════════════

def _tesseract_data(lines: list[list[tuple[str, int, int]]]) -> dict:
    """Build a tesseract image_to_data dict: lines of (text, left, width)."""
    data = {k: [] for k in
            ("text", "conf", "left", "width", "top", "height", "block_num", "par_num", "line_num")}
    for line_no, words in enumerate(lines):
        for text, left, width in words:
            data["text"].append(text)
            data["conf"].append(90)
            data["left"].append(left)
            data["width"].append(width)
            data["top"].append(100 + line_no * 30)
            data["height"].append(12)
            data["block_num"].append(1)
            data["par_num"].append(1)
            data["line_num"].append(line_no)
    return data


class TestOCRTableRecovery:

    def test_G1_columns_are_shared_across_every_row(self):
        """
        Splitting each line on its own gaps let every row invent a different
        column count, so nothing lined up. Boundaries are now projected across
        the whole block.
        """
        data = _tesseract_data([
            [("Item", 100, 60), ("Quantity", 400, 90), ("Rate", 700, 50)],
            [("Earthwork", 100, 90), ("1000", 400, 45), ("150", 700, 35)],
            [("GSB", 100, 40), ("500", 400, 40), ("600", 700, 40)],
            [("WMM", 100, 45), ("250", 400, 40), ("1200", 700, 45)],
        ])
        tables = _tables_from_ocr_data(data, page_num=3)
        assert len(tables) == 1
        table = tables[0]
        assert table.extraction_method == "ocr_layout"
        assert table.page == 3
        widths = {len(table.headers)} | {len(r) for r in table.rows}
        assert widths == {3}, f"ragged column counts across rows: {widths}"
        assert table.headers == ["Item", "Quantity", "Rate"]
        assert table.rows[0] == ["Earthwork", "1000", "150"]

    def test_G2_ocr_tables_feed_the_same_boq_pipeline(self):
        """Scanned rate schedules must reach BOQ extraction, not a parallel one."""
        data = _tesseract_data([
            [("Description", 100, 120), ("Quantity", 400, 90), ("Rate", 700, 50), ("Amount", 900, 70)],
            [("Earthwork", 100, 90), ("1000", 400, 45), ("150", 700, 35), ("150000", 900, 65)],
            [("GSB", 100, 40), ("500", 400, 40), ("600", 700, 40), ("300000", 900, 65)],
            [("WMM", 100, 45), ("250", 400, 40), ("1200", 700, 45), ("300000", 900, 65)],
        ])
        tables = _tables_from_ocr_data(data, page_num=8)
        assert tables, "no table recovered from OCR geometry"
        pages = [{"page": 8, "text": "BILL OF QUANTITIES", "tables": tables,
                  "extraction_method": "OCR"}]
        items, completeness = _extract_boq_items(pages)
        assert len(items) == 3, f"OCR table did not reach BOQ extraction: {items}"
        assert items[0]["source_page"] == 8
        assert completeness == "COMPLETE"

    def test_G3_prose_is_not_emitted_as_a_table(self):
        data = _tesseract_data([
            [("The", 100, 30), ("compensation", 140, 120), ("amount", 270, 70)],
            [("is", 100, 20), ("computed", 130, 80), ("as", 220, 20)],
        ])
        assert _tables_from_ocr_data(data, page_num=1) == []


class TestClassificationSignalCoverage:
    """
    A genuine DPR must clear the signal threshold on its own merits. The gate
    itself stays where it is — a thin document still goes to review — but a full
    NHAI DPR carrying project title, authority, contractor, BOQ and milestones
    was scoring 3 signals and being held, which blocked baseline generation.
    """

    @staticmethod
    def _doc(pages_text: list[str]) -> ProcessedDocument:
        pages = [
            ProcessedPage(
                page=i + 1,
                text=text,
                char_count=len(text),
                extraction_method="pdfplumber",
                status=PageStatus.SUCCESS,
            )
            for i, text in enumerate(pages_text)
        ]
        metadata = DocumentMetadata(
            file_name="t.pdf", file_path="/tmp/t.pdf", file_size_bytes=1000, sha256="x",
            total_pages=len(pages), pages_processed=len(pages), pages_failed=0,
            text_pages=len(pages), ocr_pages=0, table_pages=0, image_pages=0,
            total_chars=sum(len(t) for t in pages_text), processing_time_seconds=0.1,
        )
        return ProcessedDocument(metadata=metadata, pages=pages)

    def test_H1_full_dpr_clears_the_threshold(self):
        doc = self._doc([
            "GOVERNMENT OF INDIA / NHAI\n"
            "DETAILED PROJECT REPORT (DPR)\n"
            "PROJECT TITLE: Delhi Mumbai Expressway Section 1\n"
            "NAME OF PROJECT: Versioning Expressway\n"
            "AUTHORITY: National Highways Authority of India\n"
            "CONTRACTOR: L&T Construction Ltd\n"
            "SCOPE OF WORK: Construction of 6-lane divided highway.\n"
            "TOTAL PROJECT COST: Rs. 500 Crore\n"
            "LAND ACQUISITION: 45 hectares notified.\n"
            "Milestone 1: Site mobilisation — Physical weightage: 20%\n"
        ])
        result = classify_document(doc)
        assert result["dpr_signal_count"] >= 4, result
        assert result["is_valid_dpr"] is True
        assert result["document_type"] == "VALID_PROJECT_DPR"

    def test_H2_thin_generic_document_still_goes_to_review(self):
        """The widened vocabulary must not swallow the borderline band."""
        doc = self._doc([
            "DETAILED PROJECT REPORT\n"
            "Infrastructure development technical study for a public works facility.\n"
            "Project identity: Regional administration facility.\n"
            "Estimated budget: Rs. 25 Crore.\n"
            "Construction period: 18 months.\n"
            "Location: Test District, Test State.\n"
        ])
        result = classify_document(doc)
        assert result["dpr_signal_count"] < 4, result
        assert result["document_type"] == "UNCERTAIN"
        assert result["is_valid_dpr"] is None

    def test_H3_review_required_response_still_reports_a_baseline_version_key(self):
        """
        The REVIEW_REQUIRED path persists no baseline, but the response shape
        must not change under clients — a missing key is a KeyError at the far
        end, not a readable 'no baseline yet'.
        """
        import api_router
        import inspect
        source = inspect.getsource(api_router.process_and_ingest_dpr)
        review_branch = source[source.find('"status": "REVIEW_REQUIRED"'):]
        assert '"baseline_version"' in review_branch[:600]


class TestMultilingualOCRConfiguration:

    def test_G4_hindi_is_requested_for_indian_dprs(self):
        assert "hin" in OCR_LANGUAGES_PREFERRED
        assert "eng" in OCR_LANGUAGES_PREFERRED

    def test_G5_only_installed_languages_are_passed_to_tesseract(self):
        """
        Asking tesseract for a language pack it does not have makes it fail
        outright, taking the whole page down rather than degrading to English.
        """
        lang = _ocr_language()
        assert lang
        for code in lang.split("+"):
            assert code in OCR_LANGUAGES_PREFERRED or code == "eng"

    def test_G6_missing_language_packs_are_reported_not_swallowed(self):
        missing = _missing_ocr_languages()
        installed = set(_ocr_language().split("+"))
        assert set(missing).isdisjoint(installed)
        for code in OCR_LANGUAGES_PREFERRED:
            assert code in installed or code in missing, \
                f"{code} is neither used nor reported as missing"

    @pytest.mark.skipif(
        "hin" in _ocr_language(),
        reason="Devanagari pack installed — the degraded path is not exercised here",
    )
    def test_G7_english_fallback_when_devanagari_is_absent(self):
        assert _ocr_language() == "eng"
        assert "hin" in _missing_ocr_languages()
