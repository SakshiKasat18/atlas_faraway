import os
from fpdf import FPDF

# Ensure demo directory exists
demo_dir = os.path.expanduser("~/Desktop/demo")
os.makedirs(demo_dir, exist_ok=True)

class PDF(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 15)
        self.cell(0, 10, 'MONTHLY PHYSICAL PROGRESS REPORT', 0, 1, 'C')
        self.ln(5)

def create_dme_pdf():
    pdf = PDF()
    pdf.add_page()
    pdf.set_font('Arial', 'B', 12)
    pdf.cell(0, 10, 'Authority: National Highways Authority of India (NHAI)', 0, 1)
    pdf.cell(0, 10, 'Project: Delhi-Mumbai Expressway (Sohna Segment)', 0, 1)
    pdf.cell(0, 10, 'Contractor: L&T / NHAI', 0, 1)
    pdf.cell(0, 10, 'Report Period: March 2026', 0, 1)
    pdf.ln(10)
    
    pdf.set_font('Arial', '', 11)
    text = (
        "This document serves as the official Monthly Progress Report (MPR) for the "
        "Sohna Segment of the Delhi-Mumbai Expressway project. As per the latest site "
        "inspection and contractor billing statements, the earthworks, grading, and "
        "initial paving layers have proceeded ahead of the revised schedule.\n\n"
        "Key Metrics:\n"
        "- Land Acquisition: 100%\n"
        "- Utility Shifting: 98%\n"
        "- Cumulative Financial Progress: 78%\n"
        "- Cumulative Physical Progress: 67%\n\n"
        "The contractor has submitted the latest RA bill corresponding to the 67% physical "
        "completion milestone. Quality control tests on the sub-base layer have passed "
        "all NHAI safety tolerances. Next month's target is 72%."
    )
    pdf.multi_cell(0, 10, text)
    
    pdf.ln(20)
    pdf.set_font('Arial', 'I', 10)
    pdf.cell(0, 10, 'Generated via NHAI Project Management Information System (PMIS)', 0, 1, 'C')
    
    out_path = os.path.join(demo_dir, "NHAI_March2026_DME_Progress.pdf")
    pdf.output(out_path, 'F')
    print(f"Created: {out_path}")

def create_nma_pdf():
    pdf = PDF()
    pdf.add_page()
    pdf.set_font('Arial', 'B', 12)
    pdf.cell(0, 10, 'Authority: CIDCO / Adani Airport Holdings', 0, 1)
    pdf.cell(0, 10, 'Project: Navi Mumbai International Airport', 0, 1)
    pdf.cell(0, 10, 'Contractor: Hindustan Infra Construction Ltd.', 0, 1)
    pdf.cell(0, 10, 'Report Period: April 2026', 0, 1)
    pdf.ln(10)
    
    pdf.set_font('Arial', '', 11)
    text = (
        "This report outlines the development progress of the Navi Mumbai International "
        "Airport Phase III. Runway grading and terminal foundation works have been "
        "ongoing throughout the month of April.\n\n"
        "Status Update:\n"
        "- Site Clearance: 100%\n"
        "- Runway Pre-loading: 85%\n"
        "- Terminal Foundation: 30%\n"
        "- Overall Physical Progress: 42%\n\n"
        "The current physical progress of 42% is aligned with the baseline schedule. "
        "No significant delays have been encountered. Minor safety observations regarding "
        "PPE compliance were noted and addressed by the site safety officer."
    )
    pdf.multi_cell(0, 10, text)
    
    pdf.ln(20)
    pdf.set_font('Arial', 'I', 10)
    pdf.cell(0, 10, 'Approved by CIDCO Master Engineering Board', 0, 1, 'C')
    
    out_path = os.path.join(demo_dir, "CIDCO_April2026_NMA_Progress.pdf")
    pdf.output(out_path, 'F')
    print(f"Created: {out_path}")

create_dme_pdf()
create_nma_pdf()
