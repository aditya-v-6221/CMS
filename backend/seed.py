"""
Demo seed script — run from the backend/ directory:
  venv/bin/python3 seed.py
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app.core.security import hash_password
from app.db import SessionLocal
from app.models.audit_log import AuditLog
from app.models.contract import Contract
from app.models.user import User
from app.models.workflow import ContractComment, ReviewAssignment

db = SessionLocal()

# ── 1. Users ──────────────────────────────────────────────────────────────────

print("Seeding users…")

users_data = [
    dict(email="admin@demo.com", password="admin123", full_name="Aditya (Admin)",       role="admin",  department="Legal"),
    dict(email="sales@demo.com", password="sales123", full_name="Priya (Sales)",         role="editor", department="Sales"),
    dict(email="legal@demo.com", password="legal123", full_name="Rahul (Legal Counsel)", role="editor", department="Legal"),
    dict(email="viewer@demo.com",password="viewer123",full_name="Rohan (Stakeholder)",   role="viewer", department="Finance"),
]

users = {}
for ud in users_data:
    u = db.query(User).filter(User.email == ud["email"]).first()
    if not u:
        u = User(
            email=ud["email"],
            hashed_password=hash_password(ud["password"]),
            full_name=ud["full_name"],
            role=ud["role"],
            department=ud["department"],
            is_active=True,
        )
        db.add(u)
        db.flush()
        print(f"  Created {u.role}: {u.email}")
    else:
        print(f"  Exists:  {u.email}")
    users[ud["email"]] = u

db.commit()

admin  = users["admin@demo.com"]
sales  = users["sales@demo.com"]
legal  = users["legal@demo.com"]

# ── 2. Dummy upload dir + placeholder files ───────────────────────────────────

upload_dir = Path("./uploads")
upload_dir.mkdir(exist_ok=True)

def placeholder(name: str) -> str:
    p = upload_dir / name
    if not p.exists():
        p.write_bytes(b"%PDF-1.4 demo placeholder")
    return str(p)

# ── 3. Contracts ──────────────────────────────────────────────────────────────

print("\nSeeding contracts…")

today = date.today()

contracts_data = [
    # 1 — fully executed NDA (complete journey shown in audit trail)
    dict(
        title="NDA with Acme Corp",
        description="Mutual non-disclosure agreement for product collaboration.",
        original_filename="nda_acme.pdf",
        file_path=placeholder("nda_acme.pdf"),
        file_type="pdf", file_size_bytes=1024,
        contract_type="NDA", jurisdiction="IN", governing_law="Indian Contract Act 1872",
        data_region="ap-south-1",
        counterparty_name="Acme Corp", counterparty_email="legal@acme.com",
        lifecycle_status="executed",
        effective_date=today - timedelta(days=60),
        expiry_date=today + timedelta(days=305),
        esign_provider="leegality", esign_status="signed",
        esign_envelope_id="mock-leegality-envelope-1-abc123",
        owner_id=sales.id,
    ),
    # 2 — pending_signature MSA (Admin approved, sent for DocuSign)
    dict(
        title="Master Services Agreement — TechFlow GmbH",
        description="MSA covering ongoing software development services.",
        original_filename="msa_techflow.pdf",
        file_path=placeholder("msa_techflow.pdf"),
        file_type="pdf", file_size_bytes=2048,
        contract_type="MSA", jurisdiction="EU", governing_law="German Civil Code (BGB)",
        data_region="eu-west-1",
        counterparty_name="TechFlow GmbH", counterparty_email="contracts@techflow.de",
        lifecycle_status="pending_signature",
        effective_date=today,
        expiry_date=today + timedelta(days=365),
        esign_provider="docusign", esign_status="sent",
        esign_envelope_id="mock-docusign-envelope-2-def456",
        owner_id=sales.id,
    ),
    # 3 — in admin approval (Legal approved, waiting for Admin)
    dict(
        title="SLA — CloudBase Inc",
        description="Service Level Agreement with 99.9% uptime guarantee.",
        original_filename="sla_cloudbase.pdf",
        file_path=placeholder("sla_cloudbase.pdf"),
        file_type="pdf", file_size_bytes=1536,
        contract_type="SLA", jurisdiction="US", governing_law="Delaware Law",
        data_region="us-east-1",
        counterparty_name="CloudBase Inc", counterparty_email="ops@cloudbase.io",
        lifecycle_status="approval",
        effective_date=today + timedelta(days=7),
        expiry_date=today + timedelta(days=372),
        owner_id=sales.id,
    ),
    # 4 — in Legal review (Sales submitted, Legal assigned)
    dict(
        title="Vendor Agreement — Kapoor Supplies",
        description="Annual vendor contract for office supplies and logistics.",
        original_filename="vendor_kapoor.pdf",
        file_path=placeholder("vendor_kapoor.pdf"),
        file_type="pdf", file_size_bytes=900,
        contract_type="Vendor", jurisdiction="IN", governing_law="Indian Contract Act 1872",
        data_region="ap-south-1",
        counterparty_name="Kapoor Supplies Pvt Ltd", counterparty_email="procurement@kapoor.in",
        lifecycle_status="review",
        expiry_date=today + timedelta(days=180),
        owner_id=sales.id,
    ),
    # 5 — draft SOW (Sales just uploaded, not yet submitted)
    dict(
        title="Statement of Work — Phase 2 Development",
        description="SOW for Phase 2 of the mobile app development project.",
        original_filename="sow_phase2.pdf",
        file_path=placeholder("sow_phase2.pdf"),
        file_type="pdf", file_size_bytes=1200,
        contract_type="SOW", jurisdiction="GLOBAL",
        counterparty_name="BuildRight Studios", counterparty_email="hello@buildright.io",
        lifecycle_status="draft",
        expiry_date=today + timedelta(days=90),
        owner_id=sales.id,
    ),
    # 6 — expiring soon (executed)
    dict(
        title="Employment Contract — Anjali Sharma",
        description="Fixed-term employment contract, renewal pending.",
        original_filename="emp_anjali.pdf",
        file_path=placeholder("emp_anjali.pdf"),
        file_type="pdf", file_size_bytes=750,
        contract_type="Employment", jurisdiction="IN", governing_law="Indian Labour Law",
        data_region="ap-south-1",
        counterparty_name="Anjali Sharma", counterparty_email="anjali.sharma@demo.com",
        lifecycle_status="executed",
        effective_date=today - timedelta(days=335),
        expiry_date=today + timedelta(days=22),   # expiring in 22 days!
        esign_provider="leegality", esign_status="signed",
        esign_envelope_id="mock-leegality-envelope-6-ghi789",
        owner_id=sales.id,
    ),
    # 7 — expired
    dict(
        title="Partnership Agreement — Nexus Ventures",
        description="Expired partnership agreement, under renewal discussion.",
        original_filename="partnership_nexus.pdf",
        file_path=placeholder("partnership_nexus.pdf"),
        file_type="pdf", file_size_bytes=1800,
        contract_type="Partnership", jurisdiction="APAC",
        counterparty_name="Nexus Ventures", counterparty_email="deals@nexus.sg",
        lifecycle_status="expired",
        effective_date=today - timedelta(days=400),
        expiry_date=today - timedelta(days=35),
        owner_id=sales.id,
    ),
]

created_contracts = []
for cd in contracts_data:
    existing = db.query(Contract).filter(Contract.title == cd["title"]).first()
    if existing:
        print(f"  Exists:  {cd['title']}")
        created_contracts.append(existing)
    else:
        c = Contract(**cd)
        db.add(c)
        db.flush()
        created_contracts.append(c)
        print(f"  Created [{c.lifecycle_status}]: {c.title}")

db.commit()

nda, msa, sla, vendor, sow, emp, partnership = created_contracts

# ── 4. Legal review assignments ───────────────────────────────────────────────

print("\nSeeding review assignments…")

def assign_reviewer(contract, user, order=1, status="pending"):
    existing = db.query(ReviewAssignment).filter_by(contract_id=contract.id, reviewer_id=user.id).first()
    if not existing:
        kwargs = dict(contract_id=contract.id, reviewer_id=user.id, review_order=order, status=status)
        if status == "approved":
            kwargs["reviewed_at"] = datetime.now(timezone.utc) - timedelta(days=2)
        db.add(ReviewAssignment(**kwargs))

# NDA — Legal approved (complete journey)
assign_reviewer(nda, legal, status="approved")

# MSA — Legal approved (Admin also approved, now pending_signature)
assign_reviewer(msa, legal, status="approved")

# SLA — Legal approved (now in admin approval stage)
assign_reviewer(sla, legal, status="approved")

# Vendor — Legal assigned, pending review
assign_reviewer(vendor, legal, status="pending")

db.commit()
print("  Review assignments done")

# ── 5. Comments ───────────────────────────────────────────────────────────────

print("\nSeeding comments…")

comments_data = [
    (vendor.id, sales.id, "First draft uploaded. Please review Section 4.2 on payment terms.", "general"),
    (vendor.id, legal.id, "Payment terms need clarification — net 30 or net 60?", "review_note"),
    (sla.id,    legal.id, "Uptime SLA and penalty clauses reviewed and approved by Legal.", "review_note"),
    (sla.id,   admin.id,  "Pending CFO sign-off on the cost cap clause before final approval.", "approval_note"),
    (nda.id,   sales.id,  "Fully executed. Filing copy sent to legal@acme.com.", "general"),
]

for contract_id, user_id, content, ctype in comments_data:
    exists = db.query(ContractComment).filter_by(contract_id=contract_id, user_id=user_id, content=content).first()
    if not exists:
        db.add(ContractComment(contract_id=contract_id, user_id=user_id, content=content, comment_type=ctype))

db.commit()
print("  Comments done")

# ── 6. Audit logs ─────────────────────────────────────────────────────────────

print("\nSeeding audit trail…")

audit_entries = [
    # NDA — full journey: draft → review → approval → pending_signature → executed
    dict(entity_type="contract", entity_id=nda.id, action="created",                              user_id=sales.id,  new_value=json.dumps({"lifecycle_status": "draft", "title": nda.title})),
    dict(entity_type="contract", entity_id=nda.id, action="reviewers_assigned",                   user_id=sales.id,  new_value=json.dumps({"assignments": [{"user_id": legal.id}]})),
    dict(entity_type="contract", entity_id=nda.id, action="lifecycle:draft->review",              user_id=sales.id,  new_value=json.dumps({"lifecycle_status": "review"})),
    dict(entity_type="contract", entity_id=nda.id, action="review_decision:approved",             user_id=legal.id,  new_value=json.dumps({"decision": "approved"})),
    dict(entity_type="contract", entity_id=nda.id, action="lifecycle:review->approval",           user_id=legal.id,  new_value=json.dumps({"lifecycle_status": "approval"})),
    dict(entity_type="contract", entity_id=nda.id, action="approval_decision:approved",           user_id=admin.id,  new_value=json.dumps({"decision": "approved"})),
    dict(entity_type="contract", entity_id=nda.id, action="lifecycle:approval->pending_signature",user_id=admin.id,  new_value=json.dumps({"lifecycle_status": "pending_signature"})),
    dict(entity_type="contract", entity_id=nda.id, action="esign:sent",                           user_id=admin.id,  new_value=json.dumps({"provider": "leegality", "envelope_id": nda.esign_envelope_id})),
    dict(entity_type="contract", entity_id=nda.id, action="esign:webhook:signed",                 user_id=None,      new_value=json.dumps({"esign_status": "signed"})),
    dict(entity_type="contract", entity_id=nda.id, action="lifecycle:pending_signature->executed",user_id=None,      new_value=json.dumps({"lifecycle_status": "executed"})),

    # Vendor — draft → review (Legal reviewing)
    dict(entity_type="contract", entity_id=vendor.id, action="created",                           user_id=sales.id,  new_value=json.dumps({"lifecycle_status": "draft", "title": vendor.title})),
    dict(entity_type="contract", entity_id=vendor.id, action="reviewers_assigned",                user_id=sales.id,  new_value=json.dumps({"assignments": [{"user_id": legal.id}]})),
    dict(entity_type="contract", entity_id=vendor.id, action="lifecycle:draft->review",           user_id=sales.id,  new_value=json.dumps({"lifecycle_status": "review"})),

    # SLA — review → approval (waiting for Admin)
    dict(entity_type="contract", entity_id=sla.id, action="created",                              user_id=sales.id,  new_value=json.dumps({"lifecycle_status": "draft", "title": sla.title})),
    dict(entity_type="contract", entity_id=sla.id, action="reviewers_assigned",                   user_id=sales.id,  new_value=json.dumps({"assignments": [{"user_id": legal.id}]})),
    dict(entity_type="contract", entity_id=sla.id, action="lifecycle:draft->review",              user_id=sales.id,  new_value=json.dumps({"lifecycle_status": "review"})),
    dict(entity_type="contract", entity_id=sla.id, action="review_decision:approved",             user_id=legal.id,  new_value=json.dumps({"decision": "approved"})),
    dict(entity_type="contract", entity_id=sla.id, action="lifecycle:review->approval",           user_id=legal.id,  new_value=json.dumps({"lifecycle_status": "approval"})),

    # MSA — full journey to pending_signature
    dict(entity_type="contract", entity_id=msa.id, action="created",                              user_id=sales.id,  new_value=json.dumps({"lifecycle_status": "draft", "title": msa.title})),
    dict(entity_type="contract", entity_id=msa.id, action="lifecycle:draft->review",              user_id=sales.id,  new_value=json.dumps({"lifecycle_status": "review"})),
    dict(entity_type="contract", entity_id=msa.id, action="review_decision:approved",             user_id=legal.id,  new_value=json.dumps({"decision": "approved"})),
    dict(entity_type="contract", entity_id=msa.id, action="lifecycle:review->approval",           user_id=legal.id,  new_value=json.dumps({"lifecycle_status": "approval"})),
    dict(entity_type="contract", entity_id=msa.id, action="approval_decision:approved",           user_id=admin.id,  new_value=json.dumps({"decision": "approved"})),
    dict(entity_type="contract", entity_id=msa.id, action="lifecycle:approval->pending_signature",user_id=admin.id,  new_value=json.dumps({"lifecycle_status": "pending_signature"})),
    dict(entity_type="contract", entity_id=msa.id, action="esign:sent",                           user_id=admin.id,  new_value=json.dumps({"provider": "docusign", "envelope_id": msa.esign_envelope_id})),
]

for entry in audit_entries:
    if not db.query(AuditLog).filter_by(entity_id=entry["entity_id"], action=entry["action"]).first():
        db.add(AuditLog(**entry))

db.commit()
print("  Audit logs done")

# ── Summary ───────────────────────────────────────────────────────────────────

print("\n✅ Seed complete!\n")
print("Login credentials:")
print("  admin@demo.com  / admin123   (Admin — final approval, terminate, delete)")
print("  sales@demo.com  / sales123   (Sales — creates contracts, submits for review)")
print("  legal@demo.com  / legal123   (Legal — reviews contracts, approves/rejects)")
print("  viewer@demo.com / viewer123  (Stakeholder — read-only)")
print()
print("Contracts seeded:")
for c in created_contracts:
    print(f"  #{c.id:>2}  [{c.lifecycle_status:<20}]  {c.title}")
print()
print("Demo workflow:")
print("  Sales creates → submits for Legal review → Legal approves → Admin approves → eSign → Executed")

db.close()
