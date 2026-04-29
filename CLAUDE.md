# Simple CMS — CLAUDE.md

Living documentation for this project. Updated after every structural change and after each layer completes.

---

## Project Overview

A simple Contract Management System (CMS) built from scratch.
Backend: FastAPI + SQLite (FTS5) + Python. Frontend: React + Vite + Tailwind.

---

## Stack

| Component | Technology |
|-----------|------------|
| API | FastAPI |
| Database | SQLite with FTS5 (full-text search) |
| ORM | SQLAlchemy 2.0 (mapped_column style) |
| Migrations | Alembic |
| Auth | JWT via python-jose + passlib |
| Config | pydantic-settings (.env file) |
| HTTP client | httpx (eSign provider calls) |
| PDF parsing | pdfplumber + python-dateutil (NER extraction) |
| Frontend | React 18 + Vite + Tailwind CSS + axios |
| Runtime | Python 3.11+ |

---

## Project Structure

```
CMS/
├── CLAUDE.md
├── PLAN.md
├── Architecture.md
├── DEMO.md
├── frontend/                               # React + Vite + Tailwind demo UI
└── backend/
    ├── alembic.ini
    ├── requirements.txt
    ├── backend.db                          # SQLite database (dev)
    ├── app/
    │   ├── main.py                         # FastAPI app + router registration
    │   ├── db.py                           # Engine, SessionLocal, Base, fts_search()
    │   │
    │   ├── routers/                        # HTTP layer only — parse, validate, respond
    │   │   ├── auth.py                     # Register, login, token refresh, SSO
    │   │   ├── contracts.py                # Contract CRUD + upload + POST /contracts/extract (NER)
    │   │   ├── templates.py                # Template CRUD + create-from-template
    │   │   ├── workflow.py                 # Reviewers, approvers, comments, lifecycle
    │   │   ├── esign.py                    # Send for signature, status, webhooks
    │   │   ├── search.py                   # FTS + filtered repository queries
    │   │   └── audit.py                    # GET /audit (admin), GET /audit/contracts/{id}
    │   │
    │   ├── services/                       # Business logic — no HTTP concerns
    │   │   ├── auth_service.py             # Identity: register, login, JWT issue
    │   │   ├── contract_service.py         # Core contract lifecycle
    │   │   ├── template_service.py         # Template management
    │   │   ├── workflow_service.py         # Review/approval state machine
    │   │   ├── esign_service.py            # Leegality + DocuSign providers
    │   │   ├── jurisdiction_service.py     # Compliance routing + data residency (CRITICAL)
    │   │   ├── audit_service.py            # Immutable audit log writes
    │   │   ├── search_service.py           # FTS5 queries + filter builder
    │   │   ├── notification_service.py     # Email dispatch (fire-and-forget)
    │   │   └── ner_service.py              # PDF entity extraction (regex + pdfplumber)
    │   │
    │   ├── models/                         # SQLAlchemy ORM models
    │   │   ├── user.py
    │   │   ├── contract.py
    │   │   ├── audit_log.py
    │   │   ├── template.py
    │   │   ├── workflow.py                 # ReviewAssignment, ApprovalChain, ContractComment
    │   │   └── external_access.py          # ExternalAccessToken
    │   │
    │   ├── core/
    │   │   ├── config.py                   # pydantic-settings (Settings class)
    │   │   ├── rbac.py                     # require_role(), get_contract_with_access()
    │   │   └── security.py                 # Password hashing, JWT encode/decode
    │   │
    │   └── utils/
    │       └── enums.py                    # Shared string constants / controlled vocabularies
    │
    ├── migrations/
    │   ├── env.py
    │   ├── script.py.mako
    │   └── versions/
    │       └── 001_initial_schema.py
    │
    └── tests/

frontend/
    ├── package.json
    ├── vite.config.ts
    └── src/
        ├── main.tsx
        ├── api/                            # axios client with JWT interceptor
        └── pages/                          # Login, Register, Dashboard, Contracts,
                                            # ContractDetail, Upload, Search, AuditLog
```

---

## Service Responsibilities

| Service | Responsibility |
|---------|---------------|
| `auth_service` | Identity: register, login, JWT issue/verify |
| `contract_service` | Contract CRUD, file storage, metadata |
| `template_service` | Template CRUD, create-contract-from-template |
| `workflow_service` | Review/approval state machine, comments |
| `esign_service` | Provider routing (Leegality / DocuSign), envelope management |
| `jurisdiction_service` | Data residency routing, eSign provider routing, `validate_jurisdiction_rules()` enforcement (CRITICAL) |
| `audit_service` | Append-only audit log writes |
| `search_service` | FTS5 MATCH queries, filter-based list builder |
| `notification_service` | Email dispatch via BackgroundTasks (fire-and-forget) |
| `ner_service` | PDF entity extraction via regex + pdfplumber — title, counterparty, governing_law, department, dates |
| `version_service` | Git-like versioning: extract text → v1; reviewer save → v2 + diffs; merge accepted changes → final PDF via fpdf2 |
| `rbac` (core) | Access control — `require_role()`, `get_contract_with_access()` (admin → owner → department → reviewer → approver) |

---

## Build Layers

| # | Layer | Status | Key Files |
|---|-------|--------|-----------|
| 0 | Project Skeleton | ✅ Complete | Directory tree, requirements.txt |
| 1 | Core Data Model | ✅ Complete | models/, db.py, core/config.py, migrations/001 |
| 2 | API Layer | ✅ Complete | routers/auth.py, routers/contracts.py, services/auth_service + contract_service + audit_service, core/security.py + rbac.py, schemas/user.py + contract.py |
| 3 | Workflow Engine | ✅ Complete | routers/workflow.py, services/workflow_service.py, schemas/workflow.py |
| 4 | eSign Integration | ✅ Complete | routers/esign.py, services/esign_service + jurisdiction_service + notification_service, schemas/esign.py |
| 4a | Priority Fixes | ✅ Complete | jurisdiction enforcement, auto-eSign on approval, execution notifications, RBAC depth, status endpoint |
| 5 | Search + Repository | ✅ Complete | routers/search.py, services/search_service.py |
| 6 | Security + RBAC | ✅ Complete | core/rbac.py enforced across all routers; routers/audit.py; schemas/audit.py; .vscode/settings.json |
| 7 | Demo Polish | ✅ Complete | Reviewer names, comment author names, document download endpoint |
| 8 | NER Extraction | ✅ Complete | services/ner_service.py; POST /contracts/extract endpoint; pdfplumber + python-dateutil |
| 9 | Document Preview + Review | ✅ Complete | frontend/src/components/document/*; GET /preview; PUT /reviewed-content; role-based rendering |
| 10 | Contract Versioning + Diff | ✅ Complete | migrations/003-005; models/version.py; services/version_service.py; GET /versions; GET /changes; PATCH /changes/{id}; POST /review-approve; DiffViewer.jsx with merge button |

---

## Data Model

| Table | Purpose |
|-------|---------|
| `users` | Auth + RBAC (viewer / editor / admin) |
| `contracts` | Core entity — lifecycle_status, jurisdiction, esign fields |
| `contract_templates` | Pre-approved templates by jurisdiction / type |
| `review_assignments` | Parallel or sequential reviewer workflow |
| `approval_chains` | Strictly sequential approver chain |
| `contract_comments` | Threaded comments per contract |
| `external_access_tokens` | Time-limited counterparty signing links (no JWT) |
| `audit_logs` | Append-only action history with before/after JSON |
| `contracts_fts` | FTS5 virtual table — title, description, counterparty_name, contract_type, governing_law |
| `contract_versions` | Immutable content snapshots — v1=original extracted text, v2=reviewer edit, v3=approved merge |
| `contract_changes` | Per-paragraph diffs between v1 and v2; admin accepts/rejects each; status=pending/accepted/rejected |

**FTS5 triggers:** `contracts_ai` (insert) · `contracts_ad` (delete) · `contracts_au` (update)

**Design notes:**
- `lifecycle_status` and `jurisdiction` are plain string columns — controlled vocabulary enforced at Pydantic layer, not via FK.
- `audit_logs` is append-only — never update or delete rows.
- `external_access_tokens` validated on every request; no JWT issued to counterparties.

---

## Controlled Vocabularies

| Field | Values |
|-------|--------|
| `users.role` | `viewer` · `editor` · `admin` |
| `contracts.lifecycle_status` | `draft` · `review` · `approval` · `pending_signature` · `executed` · `expired` · `terminated` |
| `contracts.jurisdiction` | `IN` · `EU` · `US` · `APAC` · `GLOBAL` |
| `contracts.contract_type` | `NDA` · `MSA` · `SLA` · `SOW` · `Employment` · `Vendor` · `Partnership` · `Other` |
| `contracts.esign_provider` | `leegality` · `docusign` |
| `contracts.esign_status` | `sent` · `viewed` · `signed` · `declined` |
| `external_access_tokens.access_type` | `view` · `sign` |

---

## Running

**Backend:**
```bash
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
venv/bin/uvicorn app.main:app --reload
# API docs → http://localhost:8000/docs
```

**Frontend (demo UI):**
```bash
cd frontend
npm install
npm run dev
# → http://localhost:5173
```

---

## Known Fixes

| Issue | Fix |
|-------|-----|
| `bcrypt` 5.x incompatible with passlib 1.7.4 | Pinned `bcrypt==4.0.1` in requirements.txt |
| SQLite triggers silently dropped inside Alembic transaction | Use `op.get_bind().connection` for raw DBAPI execution |
| `pdfplumber` / `python-dateutil` not in requirements | Added both to requirements.txt for NER extraction |
| `NOT NULL constraint failed: contract_changes.contract_id` | Legacy migration 003 created these columns as NOT NULL; SQLite cannot drop NOT NULL; migration 005 drops+recreates both versioning tables with clean schema |
| Duplicate `save_review_snapshot` definitions | Two definitions in version_service.py (second shadowed first); removed the first stub; only difflib-based version remains |

---

## Change Log

| Date | Change |
|------|--------|
| 2026-04-13 | Layer 0 — project scaffolded (directory tree, requirements.txt, CLAUDE.md) |
| 2026-04-13 | Layer 1 — ORM models, Alembic migration 001, FTS5 virtual table + triggers verified |
| 2026-04-13 | Structure — `app/api/` removed; `app/routers/` confirmed as API layer |
| 2026-04-14 | Structure reframed — added routers/auth.py, routers/templates.py; added services/auth_service.py, template_service.py, jurisdiction_service.py, notification_service.py; added core/security.py, utils/enums.py |
| 2026-04-13 | Layer 2 — routers/auth.py + contracts.py written and registered; schemas/ directory added; core/rbac.py written; auth_service, contract_service, audit_service implemented; app starts clean |
| 2026-04-14 | Layer 3 — workflow_service.py (state machine + reviewer/approver/comment logic); routers/workflow.py (15 endpoints); schemas/workflow.py; router registered under /contracts |
| 2026-04-14 | Layer 4 — esign_service.py (Leegality + DocuSign + mock mode + HMAC webhooks + external tokens); jurisdiction_service.py; notification_service.py (SMTP + log fallback); routers/esign.py (10 endpoints incl. no-auth counterparty routes) |
| 2026-04-14 | Priority fixes — (1) validate_jurisdiction_rules() enforced before every eSign send; (2) auto-eSign triggered on final approver sign-off; (3) all stakeholders notified on execution; (4) RBAC depth: department-level + owner-based access in get_contract_with_access; (5) GET /contracts/{id}/status added |
| 2026-04-14 | Layer 5 — search_service.py (FTS-only, hybrid FTS+SQL, filter-only modes); routers/search.py (GET /search, GET /search/repository, GET /search/repository/export); router registered |
| 2026-04-14 | Layer 6 — RBAC enforcement: require_editor_or_above added to create/update/export contracts, submit-for-review/approval, mark-executed, assign/remove reviewers+approvers, esign send+tokens, CSV export; audit router (GET /audit admin-only, GET /audit/contracts/{id} access-gated); .vscode interpreter fixed |
| 2026-04-14 | Frontend — React + Vite + Tailwind demo UI; pages: Login, Register, Dashboard (stats + expiring), Contracts list (filters + pagination), Contract detail (status panel + workflow actions + comments + history), Upload, Search, Audit log; axios client with JWT interceptor; CORS added to backend |
| 2026-04-15 | Architecture.md — full request lifecycle documented feature-by-feature (Auth, Contract Upload, Workflow Engine, eSign Integration, Search, Audit Trail); each feature covers Flow → Files → Endpoints → Key Functions → Database → Example |
| 2026-04-15 | PLAN.md — verification checklist marked complete; architecture documentation section added |
| 2026-04-15 | CLAUDE.md — change log updated to reflect architecture documentation completion |
| 2026-04-16 | Search RBAC — `_apply_access_filter()` added to search_service; search scoped to accessible contracts (mirrors 5-grant hierarchy); viewer sees 0, legal sees assigned contracts only |
| 2026-04-16 | Audit fix — `since` parameter added to `audit_service.get_logs()`; contract audit trail now scoped to entries ≥ contract.created_at, prevents stale entries from recycled SQLite IDs |
| 2026-04-16 | Demo polish — reviewer names in status endpoint (JOIN User → `reviewer_name`); comment author names in `get_comments()` (JOIN User → `user_name`); `GET /contracts/{id}/download` FileResponse endpoint added; Download PDF button added to ContractDetailPage |
| 2026-04-21 | NER extraction — `services/ner_service.py` added (regex + pdfplumber, no ML); extracts title, counterparty_name, governing_law, department, effective_date, expiry_date; `POST /contracts/extract` endpoint added; never raises on failure |
| 2026-04-23 | Document preview — `frontend/src/components/document/` added: PdfPreviewPane, TextPreviewPane, ReviewerEditorPane, AdminCommentsPanel, FinalPreviewPane, DocumentPanel; role-based rendering (drafter/reviewer/admin); `GET /contracts/{id}/preview` and `PUT /contracts/{id}/reviewed-content` endpoints added |
| 2026-04-23 | Contract versioning — migration 003 adds `contract_versions` + `contract_changes` tables; `services/version_service.py` implements Git-like model (original=v1, review=v2, approved=v3); paragraph-level diff tracking with accept/reject per change; clean PDF generation via fpdf2 (no in-place PDF editing); `GET /contracts/{id}/final-preview` now serves merged version as clean PDF; eSign service updated to use version-merged PDF for signing |
| 2026-04-23 | DiffViewer — `frontend/src/components/document/DiffViewer.jsx` added; admin "Reviewed" tab shows per-paragraph before/after with Accept/Reject buttons; `GET /contracts/{id}/changes` and `PATCH /contracts/{id}/changes/{id}` endpoints added |
| 2026-04-23 | Schema fix — migrations 004 + 005 clean up versioning tables; 005 drops and recreates both tables to remove legacy NOT NULL columns (`contract_id`, `from_version_id`, `para_index`) that blocked reviewer saves; Alembic version manually corrected to 005; `POST /review-approve` endpoint added for admin to merge accepted changes → v3; DiffViewer gains "Merge N accepted changes" button |
