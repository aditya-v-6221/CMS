# Simple CMS — MVP Plan

## Problem

Contracts are managed via email and spreadsheets. No single system of record means missed renewals, no audit trail, and multi-week cycle times. This MVP replaces that with a tracked, workflow-driven contract lifecycle.

---

## MVP Goals

- Every contract has a single owner and a tracked lifecycle status
- Contracts move through review → approval → signature with full audit trail
- Counterparties can sign without creating an account
- Search works across all contract text (not just titles)
- Jurisdiction determines which eSign provider is used (Leegality for IN, DocuSign for all others)
- All actions are role-gated (viewer / editor / admin)

---

## Service Responsibilities

| Module | Responsibility |
|--------|---------------|
| `auth_service` | Identity: register, login, JWT issue/verify |
| `contract_service` | Contract CRUD, file storage, metadata |
| `template_service` | Template CRUD, create-contract-from-template |
| `workflow_service` | Review/approval state machine, comments |
| `esign_service` | Provider routing (Leegality / DocuSign), envelope management |
| `jurisdiction_service` | Data residency routing, compliance checks |
| `audit_service` | Append-only audit log writes |
| `search_service` | FTS5 MATCH queries, filter-based list builder |
| `notification_service` | Email dispatch via BackgroundTasks (fire-and-forget) |
| `ner_service` | PDF entity extraction — title, counterparty, governing_law, department, dates |
| `version_service` | Contract versioning: extract → v1; reviewer save → v2 + paragraph diffs; admin accept/reject; merge → final PDF |
| `rbac` (core) | Access control — `require_role()`, `get_contract_with_access()` |

---

## Layer-by-Layer Requirements

---

### Layer 1 — Core Data Model ✅ Complete

**Goal:** All tables, indexes, and FTS5 virtual table in place before any endpoint is written.

**Tables:**
- `users` — email, hashed_password, role (viewer/editor/admin), department, oauth fields
- `contracts` — lifecycle_status, jurisdiction, esign fields, effective/expiry dates, owner_id FK
- `contract_templates` — title, content, jurisdiction, contract_type, tags, is_active
- `review_assignments` — contract_id, reviewer_id, review_order, status
- `approval_chains` — contract_id, approver_id, approval_order, status
- `contract_comments` — contract_id, user_id, content, comment_type, is_resolved
- `external_access_tokens` — token (urlsafe-32), email, access_type, expires_at, is_active
- `audit_logs` — entity_type, entity_id, action, user_id, previous_value, new_value
- `contracts_fts` — FTS5 virtual table with triggers on insert/update/delete

**Constraints:**
- WAL mode + `PRAGMA foreign_keys=ON` on every connection
- FTS5 content table mirrors `contracts`; 3 triggers keep it in sync
- Lifecycle status and jurisdiction stored as plain strings (not FK) — vocabulary enforced at Pydantic layer

---

### Layer 2 — API Layer ✅ Complete

**Goal:** Running FastAPI server with auth and contract CRUD. `/docs` fully usable.

**`auth_service` + `routers/auth.py`:**
- `POST /auth/register` — create user, hash password, return JWT
- `POST /auth/login` — verify password, return JWT
- `GET /auth/me` — current user profile
- `GET /auth/users` — list users (admin only)
- `GET /auth/users/search?q=` — search users by name/email (for reviewer assignment UI)
- `PATCH /auth/users/{id}` — update role/department (admin only)

**`contract_service` + `routers/contracts.py`:**
- `POST /contracts` — upload file + metadata, create contract with `lifecycle_status="draft"`
- `GET /contracts` — list with filters (status, jurisdiction, type, counterparty, date range)
- `GET /contracts/{id}` — single contract detail
- `PATCH /contracts/{id}` — update metadata (owner or admin)
- `DELETE /contracts/{id}` — soft delete (admin only)
- `GET /contracts/export` — CSV export of current filter results

**`core/security.py`:**
- `hash_password(plain)` → bcrypt hash
- `verify_password(plain, hashed)` → bool
- `create_access_token(data, expires_delta)` → JWT string
- `decode_access_token(token)` → claims dict

**Acceptance criteria:**
- `POST /auth/register` + `POST /auth/login` → JWT returned
- `POST /contracts` with file upload → contract row created with `lifecycle_status="draft"`
- `GET /contracts` → list returns correct shape
- Unauthenticated request → 401

---

### Layer 3 — Workflow Engine ✅ Complete

**Goal:** Contracts move through the full lifecycle. State transitions are guarded.

**Lifecycle states:**
```
draft → review → approval → pending_signature → executed → expired / terminated
```

**Allowed transitions:**
| From | To | Guard |
|------|----|-------|
| draft | review | ≥ 1 reviewer assigned |
| review | approval | all reviewers approved (or admin force) |
| review | draft | any reviewer rejects |
| approval | pending_signature | all approvers approved |
| approval | review | any approver rejects |
| pending_signature | executed | eSign webhook or manual |
| executed | expired | scheduler or manual |
| any | terminated | admin only |

**`workflow_service` + `routers/workflow.py`:**
- `POST /contracts/{id}/submit-for-review`
- `POST /contracts/{id}/submit-for-approval`
- `POST /contracts/{id}/mark-executed`
- `POST /contracts/{id}/terminate` (admin)
- `GET /contracts/{id}/lifecycle-history`
- `POST /contracts/{id}/reviewers` — assign `[{user_id, review_order}]`
- `DELETE /contracts/{id}/reviewers/{uid}`
- `GET /contracts/{id}/reviewers`
- `POST /contracts/{id}/reviewers/decision` — approve/reject with comment
- `POST /contracts/{id}/approvers` — assign `[{user_id, approval_order}]`
- `DELETE /contracts/{id}/approvers/{uid}`
- `GET /contracts/{id}/approvers`
- `POST /contracts/{id}/approvers/decision`
- `GET /contracts/{id}/comments`
- `POST /contracts/{id}/comments`
- `PATCH /contracts/{id}/comments/{cid}` — mark resolved

**Review ordering rules:**
- Same `review_order` integer = parallel (all must respond before advancing)
- Different integers = sequential (order N waits for N-1 to complete)
- Approvals are always strictly sequential

**Every transition must:** update `lifecycle_status` + write audit log + trigger notification.

**Acceptance criteria:**
- Invalid transition (e.g. draft → executed) → 422
- Valid transition updates `lifecycle_status` in DB
- Audit log row written on every transition

---

### Layer 4 — eSign Integration ✅ Complete

**Goal:** Contracts can be sent for electronic signature. Counterparties sign without an account.

**Provider routing (via `jurisdiction_service`):**
- `contract.jurisdiction == "IN"` → Leegality
- All others → DocuSign
- Both providers mock cleanly when API keys are absent (dev mode)

**`esign_service` + `routers/esign.py`:**
- `POST /esign/{id}/send` — route to correct provider, store `esign_envelope_id`, set `esign_status="sent"`
- `GET /esign/{id}/status` — poll provider for current status
- `POST /esign/{id}/tokens` — generate `ExternalAccessToken` (urlsafe-32, time-limited)
- `POST /esign/webhook/leegality` — HMAC-verify + update status → transition to `executed` on completion
- `POST /esign/webhook/docusign` — HMAC-verify + update status → transition to `executed` on completion

**External (no-auth) routes:**
- `GET /external/contract/{token}` — validate token → read-only contract view
- `POST /external/contract/{token}/sign` — validate token → initiate signing

**`jurisdiction_service`:**
- `get_esign_provider(contract)` → `"leegality"` or `"docusign"`
- `get_data_region(jurisdiction)` → enforced storage region
- `validate_jurisdiction_rules(contract)` → enforces: jurisdiction set, EU requires data_region + governing_law, counterparty_email required, provider consistency

**Acceptance criteria:**
- Mock mode returns a fake envelope ID without hitting real APIs
- Webhook with bad HMAC → 403
- Webhook with valid HMAC + completed status → `lifecycle_status` transitions to `executed`
- Expired token → 404

---

### Priority Fixes ✅ Complete

**1. Jurisdiction Enforcement**
- `validate_jurisdiction_rules(contract)` in `jurisdiction_service.py` — called before every eSign send
- Checks: jurisdiction set, EU data_region + governing_law, counterparty_email present, provider consistency
- Returns a collected list of all violations in a single 422

**2. Workflow → eSign Auto-coupling**
- When the final approver approves → contract auto-transitions to `pending_signature` → `esign_service.send_for_signature` is called automatically with counterparty_email as signer
- Non-fatal: if jurisdiction rules fail, contract stays at `pending_signature` for manual retry via `POST /esign/{id}/send`

**3. Executed Contract Distribution**
- On eSign webhook `signed` event: `_notify_execution()` queries all stakeholders (owner + all reviewers + all approvers), sends `notify_lifecycle_transition` email to each
- Also sends plain-language confirmation to counterparty_email

**4. RBAC Depth**
- `get_contract_with_access` now evaluates 5 grants in order: admin → owner → **department match** → reviewer → approver
- Department comparison is case-insensitive; both user and contract must have department set
- Error message now names which grant is required

**5. Status Endpoint**
- `GET /contracts/{id}/status` — single response with: lifecycle_status, esign state (provider/status/envelope_id), reviewer list with individual statuses, approver list with individual statuses, open/total comment counts, days_until_expiry
- Registered before `/{contract_id}` to avoid route shadowing

---

### Layer 5 — Search + Repository ✅ Complete

**Goal:** Find any contract by keyword or filter combination in < 100 ms.

**`search_service` + `routers/search.py`:**
- `GET /search?q=` — FTS5 MATCH query, returns ranked contract list
- `GET /repository` — full filter builder:
  - `q` (FTS full-text)
  - `lifecycle_status`
  - `jurisdiction`
  - `contract_type`
  - `counterparty`
  - `department`
  - `owner_id`
  - `expiring_in` (days, e.g. `30`)
  - `date_from` / `date_to` (created_at range)
- `GET /repository/export` — CSV stream of current filter results

**FTS implementation:**
- `fts_search(db, query)` in `db.py` — already implemented
- Results ranked by FTS5 default BM25 rank
- Empty `q` falls back to standard SQL filter-only query

**Acceptance criteria:**
- `GET /search?q=acme` returns contracts where any FTS column contains "acme"
- `GET /repository?lifecycle_status=executed&jurisdiction=IN` returns correct filtered set
- `GET /repository/export` streams valid CSV with headers

---

### Layer 6 — Security + RBAC ✅ Complete

**Goal:** Every endpoint enforces role and ownership checks. No endpoint is reachable unauthenticated.

**`core/rbac.py`:**
- `require_role(*roles)` — FastAPI dependency factory, raises 403 if role not in list
- `require_editor_or_above` — shorthand for `require_role("editor", "admin")`
- `require_admin` — shorthand for `require_role("admin")`
- `get_contract_with_access(contract_id, db, current_user)` — returns contract if: admin, owner, assigned reviewer, or assigned approver; raises 404 if not found, 403 if no access

**Enforcement matrix:**

| Action | Minimum role |
|--------|-------------|
| View contract (own or assigned) | viewer |
| View any contract | admin |
| Upload / create contract | editor |
| Edit contract metadata | editor (own) or admin |
| Delete contract | admin |
| Assign reviewers / approvers | editor (own) or admin |
| Submit review/approval decision | assigned reviewer/approver |
| Terminate contract | admin |
| Create / edit templates | editor |
| Export CSV | editor |
| Manage users | admin |

**utils/enums.py:**
- Single source of truth for all controlled vocabulary string constants
- Imported by models, schemas, and services — no magic strings scattered across files

**Acceptance criteria:**
- Viewer cannot `POST /contracts` → 403
- Unauthenticated request to any protected route → 401
- Editor can upload but not delete → 403 on DELETE
- Admin can access any contract regardless of ownership

---

---

### Layer 8 — NER Extraction ✅ Complete

**Goal:** Pre-fill contract metadata from uploaded PDFs so editors don't type what's already in the document.

**`ner_service` + `routers/contracts.py`:**
- `POST /contracts/extract` — accepts a PDF upload, runs NER, returns partial dict; never blocks upload on failure
- Extracted fields: `title`, `counterparty_name`, `governing_law`, `department`, `effective_date`, `expiry_date`
- `contract_type` and `jurisdiction` intentionally excluded — remain manual dropdowns

**Implementation:**
- `extract_text(file_path)` — pdfplumber PDF → raw text string
- `extract_entities(file_path)` — top-level entry point; returns `{}` on any error
- `_extract_title(text)` — first line ≥ 3 words containing a contract keyword
- `_extract_counterparty(text)` — 3-pattern cascade: label → "by and between" → entity suffix near "between"
- `_extract_governing_law(text)` — 6 governing-law clause patterns
- `_extract_department(text)` — known department name list
- `_extract_date(text, kind)` — effective + expiry patterns; expiry fallback: "for a period of N months/years"
- `_parse_date(raw)` — python-dateutil fuzzy parse → ISO YYYY-MM-DD, clamped to 2000–2100

**Dependencies:** `pdfplumber`, `python-dateutil`

**Acceptance criteria:**
- `POST /contracts/extract` with a valid PDF → partial dict with any extractable fields populated
- `POST /contracts/extract` with a corrupt/non-PDF file → `{}` (no 500)
- Unauthenticated request → 401; viewer role → 403

---

## Out of Scope for MVP

- PostgreSQL migration
- S3 / object storage
- Full OAuth/SSO (only JWT for now)
- AI analysis (clause extraction, risk scoring, Q&A beyond regex NER)
- APScheduler for renewal alerts
- Rate limiting / throttling

---

## Architecture Documentation ✅ Complete

Full request lifecycle documented feature-by-feature in `Architecture.md`.

| Feature | Status |
|---------|--------|
| Feature 1 — Authentication | ✅ Documented |
| Feature 2 — Contract Upload | ✅ Documented |
| Feature 3 — Workflow Engine | ✅ Documented |
| Feature 4 — eSign Integration | ✅ Documented |
| Feature 5 — Search | ✅ Documented |
| Feature 6 — Audit Trail | ✅ Documented |

Each feature covers: Flow → Files → Endpoints → Key Functions → Database → Example.

---

## Verification Checklist

- [x] `alembic upgrade head` — clean, all tables present
- [x] `POST /auth/register` + `POST /auth/login` → JWT returned
- [x] `POST /contracts` → `lifecycle_status="draft"` in response
- [x] Invalid lifecycle transition → 422
- [x] All reviewer decisions recorded → status auto-advances
- [x] eSign send (mock) → `esign_status="sent"`, envelope ID stored
- [x] Webhook → `lifecycle_status="executed"`
- [x] `GET /search?q=acme` → FTS results ranked
- [x] Viewer role `POST /contracts` → 403
- [x] Unauthenticated → 401
- [x] `GET /repository/export` → valid CSV
- [x] Seed script populates 4 users + 7 contracts across all lifecycle stages
- [x] Frontend demo UI running on localhost:5173
- [x] End-to-end demo: draft → assign reviewer → review → approval → eSign → executed
- [x] `POST /contracts/extract` with valid PDF → returns partial metadata dict
- [x] `POST /contracts/extract` with corrupt file → `{}` (no 500)

---

## Layer 9 — Contract Versioning + Document Review (✅ Complete, 2026-04-23)

### Core Design Principle
Never edit the original PDF in-place. Maintain immutable version snapshots. Track changes as structured diffs.

### Data Model
- `contract_versions` — immutable content snapshots (v1=original, v2=review, v3=approved)
- `contract_changes` — per-paragraph diffs between v1 and v2; each has `status` (pending/accepted/rejected)

### Version Lifecycle
```
Upload PDF
  ↓
PUT /reviewed-content (reviewer saves)
  ↓ auto-creates:
  v1 (original text extracted from file)
  v2 (reviewer's full edited text)
  contract_changes (paragraph diffs between v1 and v2)
  ↓
GET /changes (admin reviews)
  ↓ PATCH /changes/{id} (accept or reject each change)
  ↓
GET /final-preview (admin sees final PDF)
  ↓ build_final_content(): v1 + accepted/pending changes merged
  ↓ fpdf2 renders clean PDF
  ↓
eSign send: uses version-merged PDF (not original file)
```

### Key Files
| File | Purpose |
|------|---------|
| `migrations/versions/003_add_contract_versions.py` | Initial versioning tables (superseded by 005) |
| `migrations/versions/004_align_versioning_with_html_flow.py` | Adds `original_pdf_url`, `current_version_id`, `rendered_pdf_path` |
| `migrations/versions/005_clean_versioning_schema.py` | Drops and recreates clean tables (removes legacy NOT NULL columns) |
| `app/models/version.py` | `ContractVersion` + `ContractChange` SQLAlchemy models |
| `app/services/version_service.py` | Extract, version, diff (difflib), merge, fpdf2 PDF generation |
| `app/schemas/contract.py` | `ContractVersionResponse`, `ContractChangeResponse`, `ChangeStatusUpdate` |
| `app/routers/contracts.py` | `GET /versions`, `GET /changes`, `PATCH /changes/{id}`, `POST /review-approve`, updated `final-preview` + `reviewed-content` |
| `frontend/src/components/document/DiffViewer.jsx` | Admin per-paragraph accept/reject UI + "Merge accepted changes" button |
| `frontend/src/components/document/FinalPreviewPane.jsx` | Admin final PDF preview (inline embed) |
| `frontend/src/components/document/DocumentPanel.jsx` | Original / Reviewed / Final tab switcher |

### API Endpoints Added
- `GET /contracts/{id}/versions` — list all versions
- `GET /contracts/{id}/changes` — admin: list all tracked paragraph changes
- `PATCH /contracts/{id}/changes/{change_id}` — admin: accept or reject a change
- `POST /contracts/{id}/review-approve` — admin: merge accepted changes → new approved version (v3)
- `GET /contracts/{id}/final-preview` — admin: returns final PDF bytes (merged content via fpdf2)
- `POST /contracts/{id}/generate-pdf` — store final PDF on disk, update `rendered_pdf_path`

### Engineering Decisions
- **No in-place PDF editing** — all previous PyMuPDF white-out + overlay code is bypassed; final document is always a fresh PDF generated by fpdf2 from merged text
- **HTML as canonical format** — `text_to_html()` converts extracted text to `<p data-field-path="...">` blocks; diff and merge operate on these blocks
- **difflib.SequenceMatcher** — paragraph-level diff between v1 and reviewer's text; handles inserts, replacements, deletions
- **Pending = included by default** — reviewer changes go in unless admin explicitly rejects them
- **Reject all = revert to original** — if admin rejects every change, final PDF = v1 content
- **Backward compatible** — `contract.reviewed_content` still updated alongside versioned storage
- **SQLite NOT NULL fix** — SQLite cannot drop NOT NULL; migration 005 recreates tables cleanly
