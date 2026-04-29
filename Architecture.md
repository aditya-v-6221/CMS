# CMS — Backend Architecture

Full request lifecycle, feature by feature. Each feature documents the flow from HTTP request → Router → Service → Database → Response.

---

## Stack

| Layer | Technology |
|-------|-----------|
| API Framework | FastAPI |
| Database | SQLite + FTS5 |
| ORM | SQLAlchemy 2.0 |
| Auth | JWT via python-jose + bcrypt |
| Config | pydantic-settings (.env) |
| eSign | Leegality (IN) + DocuSign (global) |

---

## Global Request Flow

Every request follows this pattern — no exceptions:

```
Browser
  ↓
API Client (Axios + JWT header)
  ↓
HTTP Request → FastAPI
  ↓
RBAC Guard (require_role → get_contract_with_access)
  ↓
Router (parse, validate, delegate)
  ↓
Service (business logic)
  ↓
Database (SQLite)
  ↓
Response → Browser
```

**Rules:**
- Routers never contain business logic
- Services never know about HTTP
- Audit log is written in the same transaction as every state change
- RBAC runs before every protected route

---

## Feature 1 — Authentication

### Flow

```
LoginPage
  ↓  POST /auth/login {email, password}
auth.py router
  ↓  authenticate_user(email, password)
auth_service.py
  ↓  SELECT * FROM users WHERE email = ?
users table (SQLite)
  ↓  returns user row
security.verify_password(plain, hashed)
  ↓  bcrypt match → True
security.create_access_token({sub: user.id})
  ↓  JWT with user ID + 60min expiry
auth.py router
  ↓  returns {access_token, user}
localStorage.setItem('token')
  ↓
All future requests → Authorization: Bearer eyJhbGci...
  ↓
get_current_user() decodes JWT → loads user from DB
```

---

### Files

| File | Responsibility |
|------|---------------|
| `app/routers/auth.py` | Accepts request, delegates, returns token |
| `app/services/auth_service.py` | Verifies credentials, registers users, searches users |
| `app/core/security.py` | bcrypt hashing, JWT encode/decode |
| `app/core/rbac.py` | `get_current_user()` — decodes JWT on every protected route |
| `app/models/user.py` | users table schema |

---

### Endpoints

| Method | Endpoint | Who | What |
|--------|----------|-----|------|
| POST | `/auth/register` | Anyone | Create account, hash password, save user |
| POST | `/auth/login` | Anyone | Verify credentials, return JWT |
| GET | `/auth/me` | Logged in | Return current user profile |
| GET | `/auth/users` | Admin only | List all users |
| GET | `/auth/users/search?q=` | Logged in | Search users by name/email |
| PATCH | `/auth/users/{id}` | Admin only | Update role or department |

---

### Key Functions

**`auth_service.authenticate_user(db, email, password)`**
```
1. SELECT * FROM users WHERE email = ?
2. If no user → return None → router raises 401
3. verify_password(plain, hashed) → bcrypt compare
4. If mismatch → return None → router raises 401
5. Return user object
```

**`security.create_access_token(data)`**
```
1. Copy payload {sub: user_id}
2. Add expiry: now + 60 minutes
3. jwt.encode(payload, SECRET_KEY, HS256)
4. Return token string
```

**`rbac.get_current_user(token)`**
```
1. jwt.decode(token, SECRET_KEY)
2. Extract user_id from payload['sub']
3. SELECT * FROM users WHERE id = user_id
4. Return user → available in every route handler
```

---

### Database

```sql
CREATE TABLE users (
    id              INTEGER PRIMARY KEY,
    email           VARCHAR UNIQUE NOT NULL,
    hashed_password VARCHAR NOT NULL,
    role            VARCHAR DEFAULT 'viewer',  -- viewer / editor / admin
    department      VARCHAR,
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      DATETIME
);
```

---

### Example

```
Sales logs in:
  email: sales@demo.com
  password: sales123

auth_service:
  SELECT * FROM users WHERE email = 'sales@demo.com'
  → finds row: id=2, role='editor', hashed_password='$2b$12$...'
  verify_password('sales123', '$2b$12$...') → True

security:
  create_access_token({'sub': '2'})
  → eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...

Frontend:
  localStorage['token'] = 'eyJhbGci...'

Next request (Submit for review):
  Authorization: Bearer eyJhbGci...
  get_current_user() decodes → user_id=2 → loads Sales from DB
  require_editor_or_above → role='editor' → allowed
```

---

## Feature 2 — Contract Upload

### Flow

```
UploadPage (Sales fills form + picks file)
  ↓  POST /contracts (multipart/form-data)
contracts.py router
  ↓  require_editor_or_above → verify role
  ↓  contract_service.create_contract()
contract_service.py
  ↓  saves file to ./uploads/{uuid}.pdf
  ↓  INSERT INTO contracts (...)
contracts table (SQLite)
  ↓  SQLite trigger fires automatically
contracts_fts table (FTS5 index updated)
  ↓  audit_service.log(action='created')
audit_logs table
  ↓  db.commit() — all 3 writes land together
  ↓  returns contract object
contracts.py router
  ↓  serializes via ContractResponse schema
  ↓  returns 201 Created
UploadPage → redirects to ContractDetailPage
```

---

### Files

| File | Responsibility |
|------|---------------|
| `app/routers/contracts.py` | Accepts multipart form, validates, delegates |
| `app/services/contract_service.py` | File storage, DB insert, audit log |
| `app/services/audit_service.py` | Writes created event to audit_logs |
| `app/models/contract.py` | contracts table schema |
| `app/schemas/contract.py` | ContractResponse — what gets returned |

---

### Endpoints

| Method | Endpoint | Who | What |
|--------|----------|-----|------|
| POST | `/contracts` | Editor/Admin | Upload file + metadata |
| GET | `/contracts` | All | List with filters |
| GET | `/contracts/{id}` | Access gated | Single contract |
| GET | `/contracts/{id}/status` | Access gated | Lifecycle + reviewer status + expiry |
| PATCH | `/contracts/{id}` | Editor/Admin | Update metadata |
| DELETE | `/contracts/{id}` | Admin only | Delete contract + file |
| GET | `/contracts/export` | Editor/Admin | Stream as CSV |

---

### Key Functions

**`contract_service.create_contract()`**
```
1. Generate UUID filename → save file to ./uploads/
2. INSERT INTO contracts (title, jurisdiction, counterparty, owner_id ...)
3. db.flush() → row exists but not committed yet
4. audit_service.log(action='created') → INSERT INTO audit_logs
5. db.commit() → both writes land atomically
6. Return contract object
```

**`contract_service.list_contracts()`**
```
1. Start with SELECT * FROM contracts
2. Dynamically add WHERE clauses:
   - lifecycle_status = ?
   - jurisdiction = ?
   - expiry_date <= today + N days
   - counterparty_name LIKE %?%
3. Apply skip + limit for pagination
4. Return (items, total)
```

**`contract_service.update_contract()`**
```
1. Apply only fields passed in (partial update)
2. audit_service.log(action='updated', previous_value, new_value)
3. db.commit()
4. Return updated contract
```

---

### Database

```sql
CREATE TABLE contracts (
    id                  INTEGER PRIMARY KEY,
    title               VARCHAR,
    original_filename   VARCHAR NOT NULL,
    file_path           VARCHAR NOT NULL,     -- ./uploads/uuid.pdf
    file_type           VARCHAR NOT NULL,
    file_size_bytes     INTEGER,
    contract_type       VARCHAR,              -- NDA/MSA/SLA/SOW...
    jurisdiction        VARCHAR,              -- IN/EU/US/APAC/GLOBAL
    governing_law       VARCHAR,
    data_region         VARCHAR,              -- ap-south-1 / eu-west-1
    counterparty_name   VARCHAR,
    counterparty_email  VARCHAR,
    lifecycle_status    VARCHAR DEFAULT 'draft',
    effective_date      DATE,
    expiry_date         DATE,
    esign_provider      VARCHAR,
    esign_status        VARCHAR,
    esign_envelope_id   VARCHAR,
    owner_id            INTEGER REFERENCES users(id),
    created_at          DATETIME,
    updated_at          DATETIME
);
```

---

### Why 3 writes happen in one transaction

```
db.flush()  ← contract row exists in session, not yet in DB
    ↓
audit_service.log()  ← audit row added to same session
    ↓
db.commit()  ← BOTH land in DB at the same time
    +
SQLite trigger fires  ← FTS index updated automatically
```

If any step fails → entire transaction rolls back → DB stays clean.

---

### Example

```
Sales uploads NDA with Acme Corp:
  file: nda_acme.pdf
  title: NDA with Acme Corp
  jurisdiction: IN
  counterparty_email: legal@acme.com
  expiry_date: 2027-02-14

contract_service:
  → saves file to ./uploads/3f9a1b2c.pdf
  → INSERT INTO contracts (title='NDA with Acme Corp',
      jurisdiction='IN', owner_id=2, lifecycle_status='draft')
  → INSERT INTO audit_logs (action='created', user_id=2,
      new_value={"title": "NDA with Acme Corp", "status": "draft"})
  → db.commit()

SQLite trigger (automatic):
  → INSERT INTO contracts_fts
      ('NDA with Acme Corp', 'Acme Corp', 'NDA', 'Indian Contract Act')

Router returns:
  201 Created
  { id: 8, title: 'NDA with Acme Corp', lifecycle_status: 'draft' ... }

Frontend:
  → redirects to /contracts/8
```

---

## Feature 3 — Workflow Engine

### Flow

```
ContractDetailPage (Actions panel)
  ↓  POST /contracts/{id}/submit-for-review
workflow.py router
  ↓  require_editor_or_above → get_contract_with_access
  ↓  workflow_service.submit_for_review(db, contract, user_id)
workflow_service.py
  ↓  _assert_transition('draft' → 'review') → validates allowed
  ↓  checks ≥ 1 reviewer assigned → raises 422 if none
  ↓  UPDATE review_assignments SET status='pending'
  ↓  _do_transition(db, contract, 'review', user_id)
       → contract.lifecycle_status = 'review'
       → audit_service.log(action='lifecycle:draft->review')
       → db.commit()
contracts table + audit_logs table
  ↓  returns updated contract
workflow.py router
  ↓  returns ContractResponse
ContractDetailPage re-renders with new status + audit trail entry

--- Legal Reviewer path ---

Legal opens ContractDetailPage → clicks "Approve review"
  ↓  POST /contracts/{id}/reviewers/decision { decision: 'approved' }
workflow_service.record_review_decision()
  ↓  UPDATE review_assignments SET status='approved', reviewed_at=now()
  ↓  audit_service.log('review_decision:approved')
  ↓  checks remaining pending reviewers at this review_order
  ↓  remaining == 0 → auto-advance
  ↓  _do_transition('review' → 'approval')
  ↓  db.commit()
```

---

### Files

| File | Responsibility |
|------|---------------|
| `app/routers/workflow.py` | Lifecycle endpoints + reviewer/comment CRUD |
| `app/services/workflow_service.py` | State machine, transition guards, reviewer logic, comments |
| `app/services/audit_service.py` | Writes transition audit entries (called by workflow_service) |
| `app/models/workflow.py` | ReviewAssignment, ApprovalChain, ContractComment tables |
| `app/schemas/workflow.py` | Request/response schemas for all workflow endpoints |

---

### Endpoints

| Method | Endpoint | Who | What |
|--------|----------|-----|------|
| POST | `/contracts/{id}/submit-for-review` | Editor/Admin | Draft → Review |
| POST | `/contracts/{id}/approve` | Admin only | Approval → Pending signature |
| POST | `/contracts/{id}/reject` | Admin only | Approval → Draft |
| POST | `/contracts/{id}/mark-executed` | Editor/Admin | Pending signature → Executed |
| POST | `/contracts/{id}/terminate` | Admin only | Any → Terminated |
| GET | `/contracts/{id}/lifecycle-history` | Access-gated | All lifecycle transitions |
| POST | `/contracts/{id}/reviewers` | Editor/Admin | Assign reviewers |
| GET | `/contracts/{id}/reviewers` | Access-gated | List reviewers + statuses |
| DELETE | `/contracts/{id}/reviewers/{uid}` | Editor/Admin | Remove reviewer |
| POST | `/contracts/{id}/reviewers/decision` | Any (reviewer checked in service) | Approve or reject |
| GET | `/contracts/{id}/comments` | Access-gated | List comments |
| POST | `/contracts/{id}/comments` | Any logged-in | Add comment |
| PATCH | `/contracts/{id}/comments/{cid}` | Any logged-in | Resolve comment |

---

### Key Functions

**`workflow_service._assert_transition(contract, target, is_admin)`**
```
Allowed transition table:
  draft             → review
  review            → approval, draft
  approval          → pending_signature, draft
  pending_signature → executed
  executed          → expired
  expired           → terminated
  terminated        → (none)

1. Look up allowed targets for current lifecycle_status
2. If target not in allowed → raise 422 with allowed list
3. If target is 'terminated' and not admin → raise 403
```

**`workflow_service._do_transition(db, contract, target, user_id)`**
```
1. Save previous = contract.lifecycle_status
2. contract.lifecycle_status = target
3. audit_service.log(action='lifecycle:{previous}->{target}',
     previous_value={lifecycle_status: previous},
     new_value={lifecycle_status: target})
4. db.commit()
5. db.refresh(contract)
6. Return updated contract
```

**`workflow_service.record_review_decision(db, contract, reviewer_id, decision, comment)`**
```
1. Verify reviewer is assigned to this contract → 403 if not
2. Verify contract.lifecycle_status == 'review' → 422 if not
3. UPDATE review_assignments SET status=decision, reviewed_at=now()
4. audit_service.log('review_decision:{decision}')
5. If decision == 'rejected' → db.commit() → _do_transition('review' → 'draft')
6. If decision == 'approved':
   → count remaining pending reviewers at current review_order
   → if remaining == 0 → _do_transition('review' → 'approval') [auto-advance]
   → db.commit()
```

**`workflow_service.approve_contract(db, contract, admin_id, comment)`**
```
1. Verify contract.lifecycle_status == 'approval'
2. audit_service.log('approval_decision:approved')
3. db.commit()
4. _do_transition('approval' → 'pending_signature')
5. If counterparty_email set → esign_service.send_for_signature() [auto-trigger]
6. Return contract
```

---

### Database

```sql
CREATE TABLE review_assignments (
    id           INTEGER PRIMARY KEY,
    contract_id  INTEGER REFERENCES contracts(id) ON DELETE CASCADE,
    reviewer_id  INTEGER REFERENCES users(id) ON DELETE CASCADE,
    review_order INTEGER DEFAULT 1,   -- same order = parallel; different = sequential
    status       VARCHAR DEFAULT 'pending',  -- pending | approved | rejected
    comments     TEXT,
    reviewed_at  DATETIME,
    created_at   DATETIME DEFAULT (now())
);

CREATE TABLE contract_comments (
    id           INTEGER PRIMARY KEY,
    contract_id  INTEGER REFERENCES contracts(id) ON DELETE CASCADE,
    user_id      INTEGER REFERENCES users(id) ON DELETE CASCADE,
    content      TEXT NOT NULL,
    comment_type VARCHAR DEFAULT 'general',  -- general | review_note | approval_note
    is_resolved  BOOLEAN DEFAULT FALSE,
    created_at   DATETIME DEFAULT (now())
);
```

---

### Example

```
Sales assigns Legal as reviewer, then submits for review:

  POST /contracts/4/reviewers { assignments: [{user_id: 3, review_order: 1}] }
  → INSERT INTO review_assignments (contract_id=4, reviewer_id=3, status='pending')
  → audit: reviewers_assigned

  POST /contracts/4/submit-for-review
  → _assert_transition('draft' → 'review') ✅
  → reviewers count = 1 ✅
  → UPDATE review_assignments SET status='pending'
  → lifecycle_status = 'review'
  → audit: lifecycle:draft->review
  → db.commit()

Legal logs in, opens contract, clicks "Approve review":

  POST /contracts/4/reviewers/decision { decision: 'approved' }
  → UPDATE review_assignments SET status='approved', reviewed_at=now()
  → audit: review_decision:approved
  → remaining pending at review_order=1 → 0
  → auto: _do_transition('review' → 'approval')
  → audit: lifecycle:review->approval
  → db.commit()

Admin now sees "Approve" button for this contract.
```

---

## Feature 4 — eSign Integration

### Flow

```
Admin clicks "Approve" (final approval)
  ↓  POST /contracts/{id}/approve
workflow.py router
  ↓  require_admin → get_contract_with_access
  ↓  workflow_service.approve_contract(db, contract, admin_id)
workflow_service.py
  ↓  audit_service.log('approval_decision:approved')
  ↓  _do_transition('approval' → 'pending_signature')
  ↓  counterparty_email set → esign_service.send_for_signature() [auto-triggered]
esign_service.py
  ↓  jurisdiction_service.validate_jurisdiction_rules(contract) → all checks pass
  ↓  jurisdiction_service.get_esign_provider(contract)
       → IN → leegality
       → EU/US/APAC/GLOBAL → docusign
  ↓  _leegality_send() or _docusign_send()
       → no API key → mock mode → generates fake envelope_id
       → API key set → real HTTP call to provider
  ↓  contract.esign_provider = 'leegality'
  ↓  contract.esign_envelope_id = 'mock-leegality-envelope-1-abc123'
  ↓  contract.esign_status = 'sent'
  ↓  audit_service.log('esign:sent')
  ↓  db.commit()

--- Webhook path (DocuSign/Leegality → your backend) ---

DocuSign calls:  POST /esign/webhook/docusign
  ↓  NO JWT — external server call
esign.py router
  ↓  esign_service.process_docusign_webhook(raw_body, signature)
esign_service.py
  ↓  _verify_hmac(secret, raw_body, signature) → 403 if mismatch
  ↓  parse envelope_id + status from payload
  ↓  _apply_webhook(db, envelope_id, 'signed')
       → UPDATE contracts SET esign_status='signed', lifecycle_status='executed'
       → audit_service.log('esign:webhook:signed')
       → db.commit()
       → _notify_execution() → emails owner + reviewers + counterparty
```

---

### Files

| File | Responsibility |
|------|---------------|
| `app/routers/esign.py` | Send, status, webhooks, external token routes |
| `app/services/esign_service.py` | Provider routing, mock mode, HMAC verification, webhook processing, external tokens |
| `app/services/jurisdiction_service.py` | Provider selection, compliance rule enforcement, data region routing |
| `app/services/notification_service.py` | Email dispatch — signature requests + execution notifications |
| `app/models/external_access.py` | ExternalAccessToken table |

---

### Endpoints

| Method | Endpoint | Who | What |
|--------|----------|-----|------|
| POST | `/esign/{id}/send` | Editor/Admin | Manually send for eSign |
| GET | `/esign/{id}/status` | Access-gated | Poll current envelope status |
| POST | `/esign/{id}/tokens` | Editor/Admin | Create counterparty signing link |
| POST | `/esign/webhook/leegality` | No JWT — Leegality server | Receive signed/declined event |
| POST | `/esign/webhook/docusign` | No JWT — DocuSign server | Receive completed/declined event |
| GET | `/esign/external/{token}` | No JWT — counterparty | View contract via token |
| POST | `/esign/external/{token}/sign` | No JWT — counterparty | Sign via token |

---

### Key Functions

**`esign_service.send_for_signature(db, contract, signers, user_id)`**
```
1. Verify contract.lifecycle_status == 'pending_signature' → 422 if not
2. validate_jurisdiction_rules(contract) → raise 422 with all violations if any
3. get_esign_provider(contract) → 'leegality' or 'docusign'
4. Call provider:
   Leegality: POST /v3/document → returns documentId
   DocuSign:  POST /accounts/{id}/envelopes → returns envelopeId
   Mock (no API key): generate mock-{provider}-envelope-{id}-{hex}
5. contract.esign_provider = provider
6. contract.esign_envelope_id = envelope_id
7. contract.esign_status = 'sent'
8. audit_service.log('esign:sent', new_value={provider, envelope_id})
9. db.commit()
```

**`jurisdiction_service.validate_jurisdiction_rules(contract)`**
```
Collects ALL violations before raising (not fail-fast):
  - jurisdiction must be set
  - EU contracts must have data_region set
  - EU contracts must have governing_law set
  - counterparty_email must be set
  - esign_provider must match jurisdiction routing

If violations → raise 422 with full list
```

**`jurisdiction_service.get_esign_provider(contract)`**
```
  IN              → 'leegality'
  EU/US/APAC/GLOBAL → 'docusign'
```

**`esign_service.process_docusign_webhook(db, raw_body, signature)`**
```
1. _verify_hmac(DOCUSIGN_INTEGRATION_KEY, raw_body, signature)
   → hmac.new(secret, payload, sha256).hexdigest()
   → compare_digest() — constant-time comparison → 403 if mismatch
2. Parse envelopeId + status from JSON payload
3. Map status: completed/signed → 'signed', declined → 'declined', delivered → 'viewed'
4. _apply_webhook(db, envelope_id, esign_status)
```

**`esign_service._apply_webhook(db, envelope_id, esign_status)`**
```
1. SELECT contract WHERE esign_envelope_id = envelope_id
2. contract.esign_status = esign_status
3. If esign_status == 'signed' → contract.lifecycle_status = 'executed'
4. audit_service.log('esign:webhook:{esign_status}')
5. db.commit()
6. If signed → _notify_execution(db, contract)
```

**`esign_service.create_external_token(db, contract, email, access_type, ttl_days)`**
```
1. secrets.token_urlsafe(32) → random 32-byte URL-safe token
2. INSERT INTO external_access_tokens (token, email, access_type, expires_at)
3. audit_service.log('external_token:created')
4. db.commit()
5. Return token → URL: /esign/external/{token}
```

---

### Database

```sql
-- eSign fields on contracts table (updated by esign_service)
esign_provider      VARCHAR  -- 'leegality' | 'docusign'
esign_status        VARCHAR  -- 'sent' | 'viewed' | 'signed' | 'declined'
esign_envelope_id   VARCHAR  -- documentId (Leegality) or envelopeId (DocuSign)

-- Counterparty access (no JWT issued)
CREATE TABLE external_access_tokens (
    id           INTEGER PRIMARY KEY,
    contract_id  INTEGER REFERENCES contracts(id) ON DELETE CASCADE,
    token        VARCHAR UNIQUE NOT NULL,   -- secrets.token_urlsafe(32)
    email        VARCHAR NOT NULL,          -- counterparty email
    access_type  VARCHAR NOT NULL,          -- 'view' | 'sign'
    expires_at   DATETIME NOT NULL,         -- now() + 7 days
    used_at      DATETIME,                  -- set when token is used
    is_active    BOOLEAN DEFAULT TRUE,      -- FALSE after use or revoke
    created_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at   DATETIME DEFAULT (now())
);
```

---

### Mock mode vs live mode

```
Mock mode (no API key in .env):
  LEEGALITY_API_KEY not set → _leegality_send() returns mock-leegality-envelope-1-abc123
  DOCUSIGN_INTEGRATION_KEY not set → _docusign_send() returns mock-docusign-envelope-2-def456
  Terminal logs: [ESIGN mock] Leegality envelope created: mock-...
  All audit trail entries written identically — indistinguishable from live

Live mode (API key set):
  Real HTTP POST to provider API
  Returns real envelope ID
  Provider sends email to counterparty
  DocuSign/Leegality calls your webhook when signed
```

---

### Example

```
Admin approves the NDA (jurisdiction=IN, counterparty_email=legal@acme.com):

workflow_service.approve_contract():
  → audit: approval_decision:approved
  → _do_transition('approval' → 'pending_signature')
  → audit: lifecycle:approval->pending_signature
  → counterparty_email set → esign_service.send_for_signature() auto-triggered

esign_service.send_for_signature():
  → validate_jurisdiction_rules() → all pass ✅
  → get_esign_provider() → IN → 'leegality'
  → _leegality_send() → mock mode → 'mock-leegality-envelope-1-abc123'
  → UPDATE contracts SET esign_provider='leegality',
      esign_status='sent', esign_envelope_id='mock-leegality-envelope-1-abc123'
  → audit: esign:sent {provider: leegality, envelope_id: mock-...}
  → db.commit()

Leegality calls webhook (or in demo: webhook simulated):
  POST /esign/webhook/leegality
  → HMAC verified ✅
  → status='SIGNED' → mapped to 'signed'
  → UPDATE contracts SET esign_status='signed', lifecycle_status='executed'
  → audit: esign:webhook:signed
  → _notify_execution() → emails Sales + Legal + legal@acme.com

Audit trail now shows 9 entries for the NDA — full journey from draft to executed.
```

---

## Feature 5 — Search

### Flow

```
SearchPage (user types "NDA Acme" or sets filters)
  ↓  GET /search?q=NDA+Acme  OR  GET /search/repository?jurisdiction=IN&status=review
search.py router
  ↓  get_current_user → any logged-in user can search
  ↓  search_service.search(q, filters)
search_service.py
  ↓  if q present → fts_search(db, q) → SELECT rowid FROM contracts_fts MATCH 'NDA Acme' ORDER BY rank
  ↓  returns ranked_ids list [5, 2, 8, ...]
  ↓  query.filter(Contract.id.in_(ranked_ids)) → intersect with SQL filters
  ↓  if no q → pure SQL SELECT with WHERE clauses only
contracts_fts (FTS5 virtual table)  +  contracts table
  ↓  ranked, filtered list of contracts
search.py router
  ↓  serializes via ContractListResponse schema
  ↓  returns {items, total}
SearchPage displays ranked results
```

---

### Files

| File | Responsibility |
|------|---------------|
| `app/routers/search.py` | Accepts query params, delegates to search_service, streams CSV |
| `app/services/search_service.py` | FTS5 query + SQL filter logic, CSV export |
| `app/db.py` | `fts_search()` — raw FTS5 MATCH query returning ranked IDs |
| `app/models/contract.py` | contracts table (joined after FTS) |

---

### Endpoints

| Method | Endpoint | Who | What |
|--------|----------|-----|------|
| GET | `/search?q=NDA` | All | FTS5-ranked search across 5 fields |
| GET | `/search/repository` | All | Filter-only or hybrid FTS + filters |
| GET | `/search/repository/export` | Editor/Admin | Stream filtered results as CSV |

---

### Key Functions

**`db.fts_search(db, query, limit)`**
```
1. Escape double-quotes in query string (prevents FTS5 syntax errors)
2. SELECT rowid FROM contracts_fts WHERE contracts_fts MATCH :q ORDER BY rank
3. rank = BM25 relevance score (lower = better match)
4. Return list of contract IDs in ranked order [5, 2, 8, ...]
```

**`search_service.search(db, q, filters)`**
```
Mode 1 — FTS only (q present, no filters):
  1. fts_search(db, q) → ranked_ids
  2. query.filter(Contract.id.in_(ranked_ids))
  3. Fetch all, re-sort by ranked_ids position to preserve BM25 order
  4. Return (items[skip:skip+limit], total)

Mode 2 — Hybrid (q + filters):
  1. fts_search(db, q) → ranked_ids (up to 500 candidates)
  2. query.filter(Contract.id.in_(ranked_ids))
  3. Apply SQL WHERE: jurisdiction=?, status=?, type=?, counterparty LIKE %?%, expiry_date <= ?
  4. Re-sort survivors by original FTS rank order
  5. Return (items, total)

Mode 3 — Filter only (no q):
  1. Build query with WHERE clauses only
  2. ORDER BY created_at DESC
  3. .offset(skip).limit(limit)
  4. Return (items, total)
```

**`search_service.csv_export(db, q, filters)`**
```
1. Call search() with limit=10_000 (no pagination cap)
2. Return (CSV_HEADERS, [to_csv_row(c) for c in items])
3. Router streams row-by-row via StreamingResponse (never loads full file into memory)
```

---

### Database

```sql
-- FTS5 virtual table (synced automatically by triggers)
CREATE VIRTUAL TABLE contracts_fts USING fts5(
    title,
    description,
    counterparty_name,
    contract_type,
    governing_law,
    content='contracts',
    content_rowid='id'
);

-- 3 triggers keep contracts_fts in sync automatically:
-- contracts_ai → fires on INSERT  → adds row to FTS index
-- contracts_au → fires on UPDATE  → updates FTS row
-- contracts_ad → fires on DELETE  → removes FTS row
```

---

### Why FTS5 beats LIKE queries

```
LIKE '%NDA%'           → scans every row, no index, slow at scale
FTS5 MATCH 'NDA'       → inverted index lookup, BM25 ranked, fast

BM25 ranks by:
  - how often the term appears in a document
  - how rare the term is across all documents
  → "NDA Acme" returns the NDA with Acme Corp first,
    not just any contract mentioning either word
```

FTS5 table stays in sync with `contracts` automatically — every INSERT/UPDATE/DELETE on `contracts` fires a SQLite trigger that updates `contracts_fts`. No manual sync needed.

---

### Example

```
Legal opens SearchPage and types: "Acme"

search.py router:
  GET /search?q=Acme

db.fts_search():
  SELECT rowid FROM contracts_fts WHERE contracts_fts MATCH 'Acme' ORDER BY rank
  → [1, 4]  (contract #1 NDA with Acme Corp ranks highest)

search_service:
  query.filter(Contract.id.in_([1, 4]))
  → fetches both contracts
  → re-sorts to preserve FTS rank: [contract#1, contract#4]

Router returns:
  { items: [{ id: 1, title: "NDA with Acme Corp", ... }], total: 1 }

SearchPage:
  → displays "NDA with Acme Corp" as top result
```

---

## Feature 6 — Audit Trail

### Flow

```
ContractDetailPage (audit trail panel, right column)
  ↓  GET /audit/contracts/{id}?limit=100
audit.py router
  ↓  get_current_user → get_contract_with_access
  ↓  verifies user has access to this contract first
  ↓  audit_service.get_logs(entity_type='contract', entity_id=id)
audit_service.py
  ↓  SELECT * FROM audit_logs WHERE entity_type='contract' AND entity_id=?
  ↓  ORDER BY created_at DESC
audit_logs table (SQLite)
  ↓  returns list of audit rows
audit.py router
  ↓  serializes via AuditLogListResponse schema
  ↓  returns {items, total}
ContractDetailPage renders timeline
  → actionLabel() maps action string → human label
  → actionColor() maps action → dot color
  → formatValue() parses new_value JSON → summary line
```

**Note:** The audit log is never written via HTTP. Every service (contract_service, workflow_service, esign_service) calls audit_service.log() inside its own transaction — always in the same db.flush() before the caller's db.commit().

---

### Files

| File | Responsibility |
|------|---------------|
| `app/routers/audit.py` | Two read endpoints — full log (admin) and per-contract log (access-gated) |
| `app/services/audit_service.py` | `log()` — append-only write; `get_logs()` — filtered read |
| `app/models/audit_log.py` | audit_logs table schema |
| `app/schemas/audit.py` | AuditLogResponse, AuditLogListResponse |
| `frontend/ContractDetailPage.jsx` | Renders timeline — actionLabel(), actionColor(), formatValue() |

---

### Endpoints

| Method | Endpoint | Who | What |
|--------|----------|-----|------|
| GET | `/audit` | Admin only | Full system audit log, filter by entity_type/entity_id |
| GET | `/audit/contracts/{id}` | Access-gated | Audit history for one contract |

---

### Key Functions

**`audit_service.log(db, entity_type, entity_id, action, user_id, previous_value, new_value)`**
```
1. Serialize previous_value dict → JSON string
2. Serialize new_value dict → JSON string
3. INSERT INTO audit_logs (entity_type, entity_id, action, user_id,
      previous_value, new_value, created_at)
4. db.flush()  ← NOT db.commit() — caller owns the transaction
5. Return AuditLog row

Rule: if caller rolls back → audit row rolls back too
      you can never have an audit entry for a failed action
```

**`audit_service.get_logs(db, entity_type, entity_id, skip, limit)`**
```
1. SELECT * FROM audit_logs
2. WHERE entity_type = ? AND entity_id = ?
3. ORDER BY created_at DESC
4. .offset(skip).limit(limit)
5. Return (items, total)
```

**Who calls `audit_service.log()`:**
```
contract_service  → action='created' / 'updated' / 'deleted'
workflow_service  → action='reviewers_assigned'
                  → action='lifecycle:draft->review'
                  → action='review_decision:approved'
esign_service     → action='esign:sent'
                  → action='esign:webhook:signed'
                  → action='external_token:created'

user_id = None when action originates from a webhook (no logged-in user)
→ renders as 'system' in the UI audit trail
```

---

### Database

```sql
CREATE TABLE audit_logs (
    id              INTEGER PRIMARY KEY,
    entity_type     VARCHAR NOT NULL,   -- 'contract' / 'user' / 'token'
    entity_id       INTEGER,            -- soft FK to contracts.id
    action          VARCHAR NOT NULL,   -- 'created' / 'lifecycle:draft->review' / 'esign:sent' ...
    user_id         INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- NULL = system/webhook
    previous_value  TEXT,               -- JSON string of before state
    new_value       TEXT,               -- JSON string of after state
    ip_address      VARCHAR,
    user_agent      VARCHAR,
    created_at      DATETIME DEFAULT (now())
);

-- APPEND-ONLY: rows are never updated or deleted
-- Indexed on: entity_type, entity_id, action, user_id, created_at
```

---

### Why audit_service uses flush() not commit()

```
workflow_service calls:
  _do_transition(db, contract, 'review')   ← updates lifecycle_status
      ↓
  audit_service.log(action='lifecycle:draft->review')
      ↓
  db.flush()   ← both writes exist in session, not yet in DB
      ↓
  db.commit()  ← BOTH land atomically

If _do_transition() raises an error:
  → db.rollback() fires
  → lifecycle_status update is gone
  → audit row is also gone
  → DB stays clean — no phantom audit entries
```

---

### Example

```
Legal approves the NDA:
  POST /contracts/1/reviewers/decision { decision: 'approved' }

workflow_service:
  → UPDATE review_assignments SET status='approved' WHERE reviewer_id=3
  → db.flush()
  → audit_service.log(action='review_decision:approved',
      user_id=3, new_value={"decision": "approved"})
  → db.flush()
  → all reviewers approved → _do_transition(draft→approval)
  → audit_service.log(action='lifecycle:review->approval',
      user_id=3, new_value={"lifecycle_status": "approval"})
  → db.flush()
  → db.commit()  ← all 3 writes land together

ContractDetailPage audit trail now shows:
  ✅ Reviewer approved   · User #3 · 14:22:01
  🔄 review->approval   · User #3 · 14:22:01
```

```

---

## Feature 7 — NER Extraction

### What it does

When a user uploads a contract PDF, DOCX, or image, the system automatically extracts key metadata fields from the document text — title, counterparty name, governing law, department, effective date, and expiry date — so the user doesn't have to type them manually. The extracted values pre-fill the upload form; the user reviews and corrects before saving.

---

### Flow

```
UploadPage (user picks a file)
  ↓  POST /contracts/extract  (multipart/form-data, file only)
contracts.py router
  ↓  require_editor_or_above → verify role
  ↓  save file to temp path (tempfile.NamedTemporaryFile)
  ↓  ner_service.extract_entities(tmp_path)
ner_service.py
  │
  ├── Layer 1: Document Parsing (extract_text)
  │     detect suffix → route to correct parser
  │     ├── .pdf  → _parse_pdf()
  │     │     ├── PyMuPDF (fitz) → page.get_text() per page
  │     │     ├── if text < 100 chars → scanned PDF
  │     │     │     └── page.get_pixmap(dpi=200) → PIL Image
  │     │     │           └── pytesseract.image_to_string()
  │     │     └── fallback → pdfplumber (if PyMuPDF fails)
  │     ├── .docx → _parse_docx()
  │     │     └── python-docx → paragraphs + table cells
  │     └── .png/.jpg/.tiff → _parse_image()
  │           └── PIL.Image.open() → pytesseract.image_to_string()
  │
  ├── Layer 2: BM25 Pre-filtering (_make_chunks + _bm25_top_chunks)
  │     split full text into paragraphs (split on \n\n, min 20 chars)
  │     for each field → rank chunks by field-specific query terms
  │     return top-3 highest-scoring chunks
  │     (fallback: return all chunks if BM25 unavailable or all scores=0)
  │
  └── Layer 3: Regex Extraction (per-field extractors)
        run regex patterns on top-3 chunks only (not full document)
        ├── _extract_title()     → first-page heuristic + keyword scan
        ├── _extract_counterparty() → 4-pattern cascade (label → between → suffix → hereinafter)
        ├── _extract_governing_law() → 8-pattern cascade, boilerplate stripped
        ├── _extract_department()   → 5-pattern cascade, expanded 25-name whitelist
        └── _extract_date()         → effective (7 patterns) + expiry (7 patterns + period fallback)
              └── _parse_date()     → strict format list → dateutil fallback (no fuzzy)
  │
  returns {} on any failure (never raises)
  ↓
contracts.py router
  ↓  delete temp file (os.unlink)
  ↓  return extracted dict (subset of 6 fields)
UploadPage
  ↓  pre-fills form fields with extracted values
  ↓  user reviews + edits
  ↓  user submits → POST /contracts (with file + final metadata)
```

---

### Files Modified

| File | What Changed |
|------|-------------|
| `app/services/ner_service.py` | Full rewrite — added document parsing layer (PyMuPDF, python-docx, Tesseract), BM25 pre-filtering, improved regex per field |
| `app/routers/contracts.py` | Added `POST /contracts/extract` endpoint (unchanged since Layer 8) |
| `requirements.txt` | Added `pymupdf`, `python-docx`, `pytesseract`, `Pillow`, `rank-bm25` |
| `generate_seed_pdfs.py` | New script — generates real PDF files for all 7 seed contracts using PyMuPDF |

---

### Endpoints

| Method | Endpoint | Auth | What |
|--------|----------|------|------|
| POST | `/contracts/extract` | editor+ | Upload file → extract NER fields → return dict |

---

### Key Functions

**`extract_text(file_path) → (full_text, first_page_text)`**
```
1. Detect file extension
2. .pdf  → _parse_pdf()  (PyMuPDF → pdfplumber fallback → OCR fallback)
3. .docx → _parse_docx() (python-docx paragraphs + tables)
4. image → _parse_image() (pytesseract OCR)
5. other → raise ValueError → caller returns {}
```

**`_parse_pdf(file_path) → (full_text, first_page_text)`**
```
1. PyMuPDF: fitz.open() → page.get_text() for each page
2. If total text < 100 chars → scanned PDF:
       render each page as image (get_pixmap dpi=200)
       run pytesseract.image_to_string() per page
3. Fallback: pdfplumber if PyMuPDF raises
4. If still no text → raise ValueError
```

**`_make_chunks(text) → list[str]`**
```
1. Split on \n{2,} (double newlines = paragraph boundaries)
2. Strip each chunk
3. Filter out chunks shorter than 20 chars (headers, page numbers)
4. Return paragraph list
```

**`_bm25_top_chunks(chunks, query_terms, top_n=3) → list[str]`**
```
1. Tokenise each chunk: re.split(\W+, chunk.lower())
2. Build BM25Okapi corpus from tokenised chunks
3. Score all chunks against query_terms
4. Sort by score descending, return top-3 with score > 0
5. Fallback: return all chunks if all scores = 0 or BM25 not installed
```

**`_extract_date(text, chunks, kind, effective_date) → str | None`**
```
Effective date priority order:
  1. "effective from/as of/date of DATE"   ← highest priority
  2. "Effective Date: DATE"
  3. "commences on DATE"
  4. "start date: DATE"
  5. "entered into as of DATE"             ← signing date, lower priority
  6. "entered into this/on DATE"
  7. "dated DATE"

Expiry date patterns:
  1. "expir(es/ation/ing) [date] [on] DATE"  ← covers expiring/expires/expiration
  2. "terminates on DATE"
  3. "until DATE"
  4. "end date: DATE"
  5. "expires on DATE"
  6. "through [and including] DATE"
  7. "shall remain in effect until DATE"
  Fallback: "for a term/period/duration of N months/years"

Cross-validation: expiry_date must be > effective_date (discarded if not)
```

**`_parse_date(raw) → str | None`**
```
1. Strip ordinal suffixes: "15th" → "15"
2. Try strict format list in order:
   "%B %d, %Y" / "%b %d, %Y" / "%B %d %Y" / "%d %B %Y"
   "%m/%d/%Y" / "%Y-%m-%d" / "%d-%m-%Y" / "%B, %Y"
3. Fallback: dateutil.parser.parse(fuzzy=False)
4. Accept only years 2000–2100
5. Return ISO YYYY-MM-DD or None
```

---

### BM25 Query Terms Per Field

| Field | Query Terms |
|-------|------------|
| counterparty_name | between, party, parties, client, vendor, counterparty, receiving, provider, supplier, customer, hereinafter |
| governing_law | governed, governing, law, laws, jurisdiction, applicable, construed, courts, state, subject |
| department | department, division, team, group, unit, procurement, legal, finance, hr, operations, engineering |
| effective_date | effective, dated, entered, commences, start, beginning, execution, signed |
| expiry_date | expires, expiration, expiring, terminates, termination, end, until, period, duration, valid, term, months, years |

---

### Design Decisions

| Decision | Reason |
|----------|--------|
| BM25 runs on paragraphs, not sentences | Legal dates ("Jan. 15") and entity suffixes ("Inc.") contain periods that break sentence tokenisers |
| Title uses first-page heuristic, not BM25 | Titles are structural (top of page 1), not semantic — BM25 would rank clauses mentioning "agreement" higher than the actual title line |
| `effective from` ranked above `entered into as of` | "Entered into as of" is the signing date; "effective from" is the actual start date — different things |
| `expir(es/ation/ing)` pattern covers all forms | "expiring on Jan 31" was missed by the original `expir(es/ation)` pattern |
| `fuzzy=False` in dateutil | `fuzzy=True` creates phantom dates from phrases like "as of the date hereof" |
| `extract_entities()` never raises | Parsing failures return `{}` — NER never blocks contract upload |
| pdfplumber kept as PDF fallback | Some PDFs that PyMuPDF rejects (older formats) are handled by pdfplumber |

---

### Example

```
Sales uploads vendor_kapoor.pdf via UploadPage
  ↓
POST /contracts/extract

ner_service.extract_entities('tmp/vendor_kapoor.pdf')

  extract_text():
    suffix = ".pdf" → _parse_pdf()
    fitz.open() → 2 pages extracted
    full_text length = 3200 chars → not scanned
    returns (full_text, first_page_text)

  _make_chunks():
    splits on \n\n → 8 paragraphs
    filters < 20 chars → 7 chunks kept

  _extract_title(text, first_page_text):
    scans first 20 lines of page 1
    "VENDOR AGREEMENT" → 2 words, keyword "VENDOR" matches
    returns "VENDOR AGREEMENT"

  _extract_counterparty(text, chunks):
    BM25 query: ["between", "vendor", "buyer", "supplier", ...]
    top chunk: "...Kapoor Supplies Pvt. Ltd. ... (Vendor)..."
    Pattern 1 (label): "Vendor:\s*..." → no match (label not in this format)
    Pattern 2 (by and between): matches → "Kapoor Supplies Pvt. Ltd."
    strip suffixes → "Kapoor Supplies Pvt. Ltd"
    returns "Kapoor Supplies Pvt. Ltd"

  _extract_governing_law(text, chunks):
    BM25 query: ["governed", "laws", "india", "arbitration", ...]
    top chunk: "...governed by...Indian Contract Act 1872..."
    Pattern 1: "governed by...laws of ([^.]{5,80})" → "India"
    strip boilerplate → "India"
    returns "India"

  _extract_date(kind="expiry"):
    BM25 query: ["expiring", "expire", "october", "months", ...]
    top chunk: "...expiring on October 18, 2026..."
    Pattern 1: expir(es/ation/ing)...on DATE → "October 18, 2026"
    _parse_date("October 18, 2026") → "2026-10-18"
    returns "2026-10-18"

Response:
  {
    "title": "VENDOR AGREEMENT",
    "counterparty_name": "Kapoor Supplies Pvt. Ltd",
    "governing_law": "India",
    "department": "Procurement",
    "effective_date": "2026-04-21",
    "expiry_date": "2026-10-18"
  }

UploadPage pre-fills all 6 fields.
Sales reviews, confirms, submits POST /contracts.
```
