"""
Generate real PDF files for the 7 seed contracts.
Run from backend/ directory: venv/bin/python3 generate_seed_pdfs.py
"""

import fitz  # PyMuPDF
from pathlib import Path

UPLOAD_DIR = Path("./uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

# Font sizes
H1, H2, BODY, SMALL = 16, 12, 10, 9
LINE = 14   # line height for body text
GAP  = 20  # gap between sections


def make_pdf(filename: str, sections: list[tuple[str, str]]) -> None:
    """
    sections: list of (heading, body_text) tuples.
    First section heading is the document title (H1), rest are H2.
    """
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    x, y = 60, 60

    for i, (heading, body) in enumerate(sections):
        size = H1 if i == 0 else H2
        page.insert_text((x, y), heading, fontsize=size, fontname="helv")
        y += size + 6

        # Wrap body text manually at ~75 chars
        words = body.split()
        line, lines = [], []
        for word in words:
            if len(" ".join(line + [word])) > 90:
                lines.append(" ".join(line))
                line = [word]
            else:
                line.append(word)
        if line:
            lines.append(" ".join(line))

        for ln in lines:
            if y > 800:
                page = doc.new_page(width=595, height=842)
                y = 60
            page.insert_text((x, y), ln, fontsize=BODY, fontname="helv")
            y += LINE

        y += GAP

    path = UPLOAD_DIR / filename
    doc.save(str(path))
    doc.close()
    print(f"  Generated: {filename} ({path.stat().st_size} bytes)")


# ── 1. NDA with Acme Corp ─────────────────────────────────────────────────────

make_pdf("nda_acme.pdf", [
    (
        "MUTUAL NON-DISCLOSURE AGREEMENT",
        "This Mutual Non-Disclosure Agreement (\"Agreement\") is entered into as of "
        "February 20, 2026, by and between Acme Corp, a company incorporated under "
        "the laws of India, having its registered office at 12 MG Road, Bengaluru 560001 "
        "(\"Receiving Party\"), and DataSoft Solutions Pvt. Ltd., a company incorporated "
        "under the Indian Contract Act 1872, having its principal place of business at "
        "Tower B, Cyber City, Gurugram 122002 (\"Disclosing Party\"), effective from "
        "February 20, 2026."
    ),
    (
        "1. PURPOSE",
        "The parties wish to explore a potential business collaboration related to product "
        "development and market expansion (\"Purpose\"). In connection with the Purpose, "
        "each party may disclose to the other certain confidential and proprietary information."
    ),
    (
        "2. DEFINITION OF CONFIDENTIAL INFORMATION",
        "\"Confidential Information\" means any information disclosed by one party to the "
        "other, either directly or indirectly, in writing, orally or by inspection of "
        "tangible objects, that is designated as confidential or that reasonably should be "
        "understood to be confidential given the nature of the information and circumstances "
        "of disclosure."
    ),
    (
        "3. TERM",
        "This Agreement shall commence on February 20, 2026 and shall remain in full force "
        "and effect until February 20, 2027, unless earlier terminated by either party "
        "upon thirty (30) days written notice. The confidentiality obligations shall survive "
        "termination of this Agreement for a period of three (3) years."
    ),
    (
        "4. GOVERNING LAW",
        "This Agreement shall be governed by and construed in accordance with the laws of "
        "India, specifically the Indian Contract Act 1872, without regard to its conflict "
        "of law provisions. Any disputes arising under this Agreement shall be subject to "
        "the exclusive jurisdiction of the courts of Bengaluru, India."
    ),
    (
        "5. DEPARTMENT",
        "This Agreement is managed by the Legal Department of DataSoft Solutions Pvt. Ltd. "
        "All notices shall be directed to the Legal Department at the address stated above."
    ),
    (
        "IN WITNESS WHEREOF",
        "The parties have executed this Agreement as of the date first written above.\n"
        "Counterparty: Acme Corp\nAuthorised Signatory: _______________________\n"
        "Date of Execution: February 20, 2026"
    ),
])

# ── 2. MSA — TechFlow GmbH ────────────────────────────────────────────────────

make_pdf("msa_techflow.pdf", [
    (
        "MASTER SERVICES AGREEMENT",
        "This Master Services Agreement (\"Agreement\") is entered into as of April 21, 2026, "
        "by and between DataSoft Solutions Pvt. Ltd., a company incorporated in India "
        "(\"Service Provider\"), and TechFlow GmbH, a company incorporated under the laws "
        "of Germany, having its registered office at Unter den Linden 10, 10117 Berlin "
        "(\"Client\"), effective from April 21, 2026."
    ),
    (
        "1. SCOPE OF SERVICES",
        "Service Provider agrees to provide software development and consulting services "
        "as described in Statements of Work (\"SOWs\") to be agreed upon by the parties "
        "from time to time. Each SOW shall form part of and be governed by this Agreement."
    ),
    (
        "2. TERM",
        "This Agreement shall commence on April 21, 2026 and continue for an initial term "
        "of twelve (12) months, expiring on April 21, 2027, unless earlier terminated in "
        "accordance with Section 8. The Agreement shall automatically renew for successive "
        "one-year terms unless either party provides 60 days written notice of non-renewal."
    ),
    (
        "3. PAYMENT",
        "Client shall pay Service Provider in accordance with the rates set out in each SOW. "
        "All invoices are due within thirty (30) days of receipt. Amounts not paid by the "
        "due date shall accrue interest at 1.5% per month."
    ),
    (
        "4. GOVERNING LAW",
        "This Agreement shall be governed by and construed in accordance with the laws of "
        "Germany, specifically the German Civil Code (BGB), without reference to conflict "
        "of law principles. The courts of Berlin, Germany shall have exclusive jurisdiction "
        "over any disputes arising under this Agreement."
    ),
    (
        "5. DATA RESIDENCY",
        "All personal data processed under this Agreement shall be stored in the EU (eu-west-1 "
        "region) in compliance with the General Data Protection Regulation (GDPR). The parties "
        "agree to execute a Data Processing Agreement as an addendum to this Agreement."
    ),
    (
        "6. DEPARTMENT",
        "This Agreement is initiated by the Procurement Department of TechFlow GmbH and "
        "managed by the Legal Department of DataSoft Solutions Pvt. Ltd."
    ),
    (
        "IN WITNESS WHEREOF",
        "Client: TechFlow GmbH\nAuthorised Signatory: _______________________\n"
        "Date: April 21, 2026"
    ),
])

# ── 3. SLA — CloudBase Inc ────────────────────────────────────────────────────

make_pdf("sla_cloudbase.pdf", [
    (
        "SERVICE LEVEL AGREEMENT",
        "This Service Level Agreement (\"Agreement\") is entered into as of April 28, 2026, "
        "by and between DataSoft Solutions Pvt. Ltd. (\"Service Provider\") and CloudBase Inc., "
        "a corporation incorporated in the State of Delaware, United States, having its "
        "principal place of business at 100 Cloud Drive, San Francisco, CA 94105 "
        "(\"Client\"), effective from April 28, 2026."
    ),
    (
        "1. SERVICE COMMITMENT",
        "Service Provider commits to maintaining 99.9% uptime for all production services "
        "as defined in Schedule A. Downtime is measured monthly, excluding scheduled "
        "maintenance windows communicated at least 48 hours in advance."
    ),
    (
        "2. TERM",
        "This Agreement shall commence on April 28, 2026 and shall remain valid until "
        "April 28, 2027, for an initial term of twelve (12) months. Renewal shall be "
        "subject to written agreement of both parties no later than 30 days prior to expiration."
    ),
    (
        "3. PENALTIES",
        "In the event uptime falls below the committed level, Client shall be entitled to "
        "service credits as follows: below 99.9% — 10% monthly fee credit; below 99.0% — "
        "25% credit; below 95.0% — 50% credit. Credits are the sole remedy for downtime."
    ),
    (
        "4. GOVERNING LAW",
        "This Agreement shall be governed by and construed in accordance with the laws of "
        "the State of Delaware, United States, without regard to its conflict of law "
        "provisions. The courts of Delaware shall have exclusive jurisdiction."
    ),
    (
        "5. DEPARTMENT",
        "This Agreement is managed by the Operations Department of CloudBase Inc. and the "
        "Engineering Department of DataSoft Solutions Pvt. Ltd."
    ),
    (
        "IN WITNESS WHEREOF",
        "Client: CloudBase Inc.\nAuthorised Signatory: _______________________\n"
        "Date: April 28, 2026"
    ),
])

# ── 4. Vendor Agreement — Kapoor Supplies ─────────────────────────────────────

make_pdf("vendor_kapoor.pdf", [
    (
        "VENDOR AGREEMENT",
        "This Vendor Agreement (\"Agreement\") is entered into as of April 21, 2026, "
        "by and between DataSoft Solutions Pvt. Ltd., a company incorporated in India "
        "(\"Buyer\"), and Kapoor Supplies Pvt. Ltd., a private limited company incorporated "
        "under the Companies Act 2013, having its registered office at 45 Industrial Area, "
        "Phase II, Chandigarh 160002 (\"Vendor\"), governed by the Indian Contract Act 1872."
    ),
    (
        "1. SCOPE OF SUPPLY",
        "Vendor shall supply office supplies, stationery, and logistics services as "
        "specified in Purchase Orders issued by Buyer from time to time. Vendor shall "
        "fulfil each Purchase Order within 5 business days of receipt."
    ),
    (
        "2. TERM",
        "This Agreement shall be valid for a period of six (6) months from the date of "
        "execution, expiring on October 18, 2026, unless renewed by mutual written consent. "
        "Either party may terminate this Agreement with 30 days written notice."
    ),
    (
        "3. PAYMENT TERMS",
        "Buyer shall pay Vendor within thirty (30) days of receipt of a valid invoice. "
        "All prices are inclusive of applicable taxes unless stated otherwise. "
        "Disputed invoices must be raised within 7 days of receipt."
    ),
    (
        "4. GOVERNING LAW",
        "This Agreement shall be governed by and construed in accordance with the laws of "
        "India, specifically the Indian Contract Act 1872. Any disputes shall be resolved "
        "by arbitration in New Delhi under the Arbitration and Conciliation Act 1996."
    ),
    (
        "5. DEPARTMENT",
        "This Agreement is managed by the Procurement Department of DataSoft Solutions "
        "Pvt. Ltd. All purchase orders shall be issued by the Procurement team."
    ),
    (
        "IN WITNESS WHEREOF",
        "Vendor: Kapoor Supplies Pvt. Ltd.\nAuthorised Signatory: _______________________\n"
        "Date: April 21, 2026"
    ),
])

# ── 5. Statement of Work — Phase 2 ────────────────────────────────────────────

make_pdf("sow_phase2.pdf", [
    (
        "STATEMENT OF WORK — PHASE 2 DEVELOPMENT",
        "This Statement of Work (\"SOW\") is entered into as of April 21, 2026, "
        "by and between DataSoft Solutions Pvt. Ltd. (\"Client\") and BuildRight Studios, "
        "a creative technology studio having its principal office at 88 Innovation Lane, "
        "Singapore 018989 (\"Vendor\"), pursuant to the Master Services Agreement "
        "dated January 1, 2026."
    ),
    (
        "1. PROJECT SCOPE",
        "Vendor shall design, develop, and deliver the Phase 2 mobile application as "
        "described in Appendix A. Phase 2 includes: user authentication module, "
        "push notifications, in-app payments integration, and analytics dashboard."
    ),
    (
        "2. TIMELINE AND MILESTONES",
        "Project commencement: April 21, 2026. Beta delivery: June 30, 2026. "
        "User Acceptance Testing (UAT): July 1 – July 15, 2026. "
        "Production go-live: July 20, 2026. This SOW shall expire on July 20, 2026 "
        "upon successful delivery and sign-off."
    ),
    (
        "3. FEES",
        "Client shall pay Vendor a fixed fee of USD 150,000 for the Phase 2 deliverables, "
        "payable in three equal instalments: 33% on signing, 33% on beta delivery, "
        "and 34% on production go-live."
    ),
    (
        "4. GOVERNING LAW",
        "This SOW shall be governed by the laws applicable under the Master Services "
        "Agreement. In the absence of a specific governing law clause, the laws of "
        "Singapore shall apply."
    ),
    (
        "5. DEPARTMENT",
        "This SOW is managed by the Engineering Department of DataSoft Solutions Pvt. Ltd. "
        "The Engineering team shall serve as the primary point of contact for all "
        "technical deliverable reviews."
    ),
    (
        "IN WITNESS WHEREOF",
        "Vendor: BuildRight Studios\nAuthorised Signatory: _______________________\n"
        "Date: April 21, 2026"
    ),
])

# ── 6. Employment Contract — Anjali Sharma ────────────────────────────────────

make_pdf("emp_anjali.pdf", [
    (
        "FIXED-TERM EMPLOYMENT CONTRACT",
        "This Fixed-Term Employment Contract (\"Agreement\") is entered into as of "
        "May 21, 2025, by and between DataSoft Solutions Pvt. Ltd., a company "
        "incorporated in India under the Companies Act 2013 (\"Employer\"), and "
        "Anjali Sharma, an individual residing at 22 Residency Road, Bengaluru 560025 "
        "(\"Employee\"), effective from May 21, 2025."
    ),
    (
        "1. POSITION AND DUTIES",
        "Employee is engaged as Senior Product Manager, reporting to the Vice President "
        "of Product. Employee shall perform all duties and responsibilities associated "
        "with this role as assigned by the Employer from time to time."
    ),
    (
        "2. TERM OF EMPLOYMENT",
        "This Agreement is for a fixed term commencing on May 21, 2025 and expiring on "
        "May 13, 2026, unless earlier terminated in accordance with this Agreement or "
        "extended by mutual written consent at least 30 days prior to the expiry date."
    ),
    (
        "3. COMPENSATION",
        "Employee shall receive a gross monthly salary of INR 2,50,000, payable on the "
        "last working day of each month. Employee shall be eligible for an annual "
        "performance bonus of up to 20% of annual CTC, subject to performance review."
    ),
    (
        "4. GOVERNING LAW",
        "This Agreement shall be governed by and construed in accordance with Indian "
        "Labour Law, including the Industrial Employment (Standing Orders) Act 1946 "
        "and the applicable state-specific shops and establishments legislation."
    ),
    (
        "5. DEPARTMENT",
        "Employee shall be part of the Product Department. HR Department shall maintain "
        "Employee records and administer all HR processes under this Agreement."
    ),
    (
        "IN WITNESS WHEREOF",
        "Counterparty: Anjali Sharma\nSignature: _______________________\n"
        "Date of Execution: May 21, 2025"
    ),
])

# ── 7. Partnership Agreement — Nexus Ventures ─────────────────────────────────

make_pdf("partnership_nexus.pdf", [
    (
        "PARTNERSHIP AGREEMENT",
        "This Partnership Agreement (\"Agreement\") is entered into as of March 17, 2025, "
        "by and between DataSoft Solutions Pvt. Ltd., a company incorporated in India "
        "(\"Party A\"), and Nexus Ventures Pte. Ltd., a company incorporated under the "
        "laws of Singapore, having its registered office at 1 Raffles Place, #20-01, "
        "Singapore 048616 (\"Partner\"), effective from March 17, 2025."
    ),
    (
        "1. NATURE OF PARTNERSHIP",
        "The parties agree to collaborate on joint go-to-market activities, co-sell "
        "opportunities, and technology integration in the Asia-Pacific region. Each "
        "party shall retain its independent legal status and neither party is authorised "
        "to bind the other in any legal obligation."
    ),
    (
        "2. TERM",
        "This Agreement shall commence on March 17, 2025 and shall expire on "
        "March 17, 2026, for an initial term of twelve (12) months. The Agreement "
        "has expired and is currently under renewal discussion between the parties."
    ),
    (
        "3. REVENUE SHARING",
        "Revenue from joint opportunities shall be shared 60/40 between Party A and "
        "Partner respectively, unless otherwise agreed in writing per opportunity. "
        "Revenue reconciliation shall occur quarterly."
    ),
    (
        "4. GOVERNING LAW",
        "This Agreement shall be governed by and construed in accordance with the laws "
        "of Singapore. Any dispute arising under or in connection with this Agreement "
        "shall be submitted to the Singapore International Arbitration Centre (SIAC) "
        "for arbitration under the SIAC Rules."
    ),
    (
        "5. DEPARTMENT",
        "This Agreement is managed by the Business Development Department of both parties. "
        "The BD team shall serve as primary liaisons for all partnership activities."
    ),
    (
        "IN WITNESS WHEREOF",
        "Partner: Nexus Ventures Pte. Ltd.\nAuthorised Signatory: _______________________\n"
        "Date: March 17, 2025"
    ),
])

print("\nDone. All 7 seed PDFs generated in uploads/")
