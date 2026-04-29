# Single source of truth for all controlled vocabularies.
# Import from here — never use magic strings in routers, services, or models.

ROLES = ("viewer", "editor", "admin")

LIFECYCLE_STATUSES = (
    "draft",
    "review",
    "approval",
    "pending_signature",
    "executed",
    "expired",
    "terminated",
)

JURISDICTIONS = ("IN", "EU", "US", "APAC", "GLOBAL")

CONTRACT_TYPES = (
    "NDA",
    "MSA",
    "SLA",
    "SOW",
    "Employment",
    "Vendor",
    "Partnership",
    "Other",
)

ESIGN_PROVIDERS = ("leegality", "docusign")
ESIGN_STATUSES = ("sent", "viewed", "signed", "declined")

COMMENT_TYPES = ("general", "review_note", "approval_note")

REVIEW_STATUSES = ("pending", "in_progress", "approved", "rejected")
APPROVAL_STATUSES = ("pending", "approved", "rejected")

ACCESS_TYPES = ("view", "sign")

FILE_TYPES = ("pdf", "docx")
