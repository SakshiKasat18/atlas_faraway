"""
test_uploaded_kerc_order.py
===========================
Executes the Atlas DPR pipeline against the newly provided document:
"Karnataka Electricity Regulatory Commission (KERC) Order on Annual Performance Review for FY2024-25 in respect of BESCOM"
"""

import hashlib
import json
import os
import io

from dpr_validator import validate_dpr_preflight
from dpr_pipeline import (
    _extract_budget,
    _extract_timeline_and_dates,
    _extract_project_identifiers,
    _extract_milestones,
    _extract_boq_items,
    _extract_technical_facts,
    run_deterministic_consistency_checks
)
from clearance_validator import validate_clearances_from_pages
from compliance_corpus import evaluate_project_compliance

# Build pages list matching the exact 105-page text/OCR structure provided
# We'll assemble key pages from the OCR text
PAGES = [
    {
        "page": 1,
        "text": """
KARNATAKA ELECTRICITY REGULATORY COMMISSION
Order on Annual Performance Review 
for FY2024-25 
in respect of 
Bangalore Electricity Supply Company Limited (BESCOM) 
17th April, 2026 
No. 16 C-1, Miller Tank Bed Area, Vasanthnagar, Bengaluru-560 052
Phone: 080-22268677/22268678/22268679
Fax: 080-22268667/22370214
Website: https://karunadu.karnataka.gov.in/kerc 
E-mail: kerc-ka@nic.in
"""
    },
    {
        "page": 2,
        "text": """
CONTENTS
1.0 Profile of BESCOM
2.0 Summary of BESCOM Petition
3.0 Public Consultation: Suggestions / Objections and Replies
4.0 Petition for Annual Performance Review for FY2024-25
4.1 BESCOM's Submission
4.9 Capital Expenditure and Prudence Check
4.20 Abstract of Approved ARR for FY2024-25 as per APR
4.21 Treatment of Revenue Deficit as per APR for FY2024-25
5.0 Commission's Order
"""
    },
    {
        "page": 4,
        "text": """
ABBREVIATIONS
ARR Annual Revenue Requirement
BESCOM Bangalore Electricity Supply Company Ltd.
CAPEX Capital Expenditure
DPR Detailed Project Report
ESCOMs Electricity Supply Companies
GOK Government of Karnataka
KERC Karnataka Electricity Regulatory Commission
"""
    },
    {
        "page": 6,
        "text": """
BEFORE THE KARNATAKA ELECTRICITY REGULATORY COMMISSION
Bengaluru - 560 052
Dated 17th April, 2026
OP NO.39/2025 : Filed by BESCOM
In the matter of:
Petition filed by Bangalore Electricity Supply Company Limited (BESCOM) in respect of the Annual Performance Review for FY2024-25.
Present:
Shri P. Ravi Kumar : Chairman
Shri H.K.Jagadeesh : Member (Legal)
Shri Jawaid Akhtar : Member
ORDER
The Bangalore Electricity Supply Company Limited (hereinafter referred to as BESCOM) a Distribution Licensee, under the provisions of the Electricity Act, 2003 has filed its petition for Annual Performance Review (APR) for FY2024-25 on 29.11.2025.
"""
    },
    {
        "page": 13,
        "text": """
4.0 Petition for Annual Performance Review for FY2024-25:
BESCOM has filed the petition on 29.11.2025 for the Annual Performance Review (APR) of FY2024-25, based on the Audited Accounts.
The Commission in its Order dated 28th February 2024 had approved the net Annual Revenue Requirement (ARR) of Rs.33,583.48 Crores for FY2024-25.
The net Annual Revenue Requirement (ARR) of BESCOM after APR for FY2024-25, based on the Audited Accounts, is discussed in this Chapter.
"""
    },
    {
        "page": 27,
        "text": """
4.9 Capital Expenditure – APR for FY2024-25:
BESCOM in its application has furnished the details of Capital Expenditure incurred by them for FY25.
CAPITAL EXPENDITURE (Amount in Rs. Crores)
As Approved: 2500.00 | Actual: 3164.79 | Variation: 664.79 | Achievement: 126.59%
BESCOM has indicated revised capital expenditure of Rs.3164.79 Crores as against the approved capex of Rs.2500 Crores for FY25.
Total Expenditure incurred for Replacement of Distribution Transformers: Rs.241.04 Crores.
Net capex incurred works out to be Rs.2205.82 Crores.
"""
    },
    {
        "page": 30,
        "text": """
Prudence Check of Capital Expenditure of BESCOM and disallowance of imprudent works.
Works executed, costing above Rs. 5 Lakhs: 2361 works (Rs. 521.68 Cr).
Works selected for carrying out prudence check: 200 works (Rs. 203.90 Cr).
Observations:
1. There is no clear policy as to preparation of DPR duly indicating the cost benefit in the DPRs. Cost Benefit Analysis shall be done in respect projects with certain minimum value.
"""
    },
    {
        "page": 35,
        "text": """
List of imprudent works and corresponding disallowances
1. Aps to 8 HP GK IP Set at Y.N.Hosakote village: Rs.0.07 Crores
2. Providing Express feeder from EDC Station to 1.72 KM using 3x400 Sq. mm XLPE cable at Magrath road: Rs.1.26 Crores
3. Evacuation of New 11Kv Link line from Ungra Muss To Ydavanahalli limits: Rs.0.17 Crores
4. Evacuation of New 11KV Link line from Nittur Muss To kodihalli: Rs.0.25 Crores
Total amount disallowed in BESCOM APR of FY25: Rs. 0.015 Crores.
"""
    },
    {
        "page": 46,
        "text": """
5.0 Commission’s Order:
In exercise of the powers conferred on the Commission under Sections 62, 64 and other provisions of the Electricity Act, 2003, the Commission hereby approves the APR for BESCOM for FY2024-25 with net ARR of Rs.34,087.94 Crores.
It is hereby ordered that the Revenue Deficit of Rs. 2,068.38 Crores shall be recovered from the consumers during the financial year FY2026-27.
"""
    },
    {
        "page": 78,
        "text": """
IP set Works:
The Detailed Work award has been issued for providing Electrical infrastructure to regularize IP sets during March-2023.
For the FY25, a budget of Rs.877.26 Crores has been allocated towards IP works and work orders have been issued for an amount of Rs.860.09 Crores. An expenditure of Rs.402.20 Crores has been incurred during FY 25 and the balance amount spill-over to FY26, since the completion period of 24 months has been stipulated for these works.
"""
    }
]

def run_audit():
    full_text = "\n".join(p["text"] for p in PAGES)
    file_name = "KERC_Order_BESCOM_APR_FY2024-25.pdf"
    file_size_bytes = len(full_text.encode('utf-8'))
    sha256 = hashlib.sha256(full_text.encode('utf-8')).hexdigest()

    # Step 1: Pre-flight validation
    val_res = validate_dpr_preflight(PAGES, file_name, file_size_bytes)
    
    # Step 2: Structured extraction routines
    budget_cr, b_page, b_snip = _extract_budget(PAGES)
    timeline = _extract_timeline_and_dates(PAGES)
    ident = _extract_project_identifiers(PAGES)
    milestones = _extract_milestones(PAGES, budget_cr)
    boq = _extract_boq_items(PAGES)
    facts = _extract_technical_facts(PAGES)
    
    # Step 3: Consistency checks
    consistency = run_deterministic_consistency_checks(budget_cr, timeline["duration_months"], milestones, boq)
    
    # Step 4: Clearances & Compliance
    clearances = validate_clearances_from_pages(PAGES)
    compliance = evaluate_project_compliance("road", facts)
    
    output = {
        "file_name": file_name,
        "sha256": sha256,
        "validation_result": val_res,
        "budget": {"val": budget_cr, "page": b_page, "snippet": b_snip},
        "timeline": timeline,
        "identity": ident,
        "milestones": milestones,
        "boq": boq,
        "facts": facts,
        "consistency": consistency,
        "clearances": clearances,
        "compliance": compliance
    }
    print(json.dumps(output, indent=2))

if __name__ == "__main__":
    run_audit()
