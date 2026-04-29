"""
Feature verification test script.
Run from backend/ directory with the server running:
  venv/bin/python3 test_features.py
"""
import io
import json

import httpx

BASE = "http://localhost:8000"
PASS = "✅ PASS"
FAIL = "❌ FAIL"
results = []


def check(name, ok, detail=""):
    tag = PASS if ok else FAIL
    results.append((tag, name, detail))
    line = f"  {tag}  {name}"
    if detail:
        line += f"  ({detail})"
    print(line)


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def login(email, password):
    r = httpx.post(f"{BASE}/auth/login", data={"username": email, "password": password})
    if r.status_code == 200:
        return r.json()["access_token"]
    return ""


# ─────────────────────────────────────────────────────────────────────────────
print("=" * 60)
print("FEATURE 1 — Authentication")
print("=" * 60)

admin_tok  = login("admin@demo.com",  "admin123")
sales_tok  = login("sales@demo.com",  "sales123")
legal_tok  = login("legal@demo.com",  "legal123")
viewer_tok = login("viewer@demo.com", "viewer123")

check("POST /auth/login (admin)",  bool(admin_tok),  "token returned")
check("POST /auth/login (sales)",  bool(sales_tok),  "token returned")
check("POST /auth/login (legal)",  bool(legal_tok),  "token returned")
check("POST /auth/login (viewer)", bool(viewer_tok), "token returned")

r = httpx.post(f"{BASE}/auth/login", data={"username": "admin@demo.com", "password": "wrong"})
check("POST /auth/login (wrong password → 401)", r.status_code == 401)

r = httpx.get(f"{BASE}/auth/me", headers=auth_headers(admin_tok))
check("GET /auth/me (admin)", r.status_code == 200 and r.json()["role"] == "admin")

r = httpx.get(f"{BASE}/auth/me")
check("GET /auth/me (no token → 401)", r.status_code == 401)

r = httpx.get(f"{BASE}/auth/users", headers=auth_headers(admin_tok))
check("GET /auth/users (admin)", r.status_code == 200 and len(r.json()) >= 4, f"{len(r.json())} users")

r = httpx.get(f"{BASE}/auth/users", headers=auth_headers(viewer_tok))
check("GET /auth/users (viewer → 403)", r.status_code == 403)

r = httpx.get(f"{BASE}/auth/users/search?q=legal", headers=auth_headers(sales_tok))
check("GET /auth/users/search?q=legal", r.status_code == 200 and len(r.json()) >= 1)

r = httpx.get(f"{BASE}/auth/users/search?q=legal")
check("GET /auth/users/search (no token → 401)", r.status_code == 401)

# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 60)
print("FEATURE 2 — Contract Upload")
print("=" * 60)

# Create contract
file_bytes = b"%PDF-1.4 test contract content"
r = httpx.post(
    f"{BASE}/contracts",
    headers=auth_headers(sales_tok),
    data={
        "title": "Test NDA for Feature Check",
        "contract_type": "NDA",
        "jurisdiction": "IN",
        "counterparty_name": "Test Corp",
        "counterparty_email": "test@testcorp.com",
        "governing_law": "Indian Contract Act 1872",
        "data_region": "ap-south-1",
    },
    files={"file": ("test_contract.pdf", io.BytesIO(file_bytes), "application/pdf")},
)
check("POST /contracts (sales creates NDA)", r.status_code == 201, f"status={r.status_code}")
test_contract_id = r.json().get("id") if r.status_code == 201 else None
if test_contract_id:
    check("  → lifecycle_status = draft", r.json()["lifecycle_status"] == "draft")
    check("  → jurisdiction = IN", r.json()["jurisdiction"] == "IN")

# Viewer cannot create
r = httpx.post(
    f"{BASE}/contracts",
    headers=auth_headers(viewer_tok),
    data={"title": "Viewer contract"},
    files={"file": ("v.pdf", io.BytesIO(b"%PDF"), "application/pdf")},
)
check("POST /contracts (viewer → 403)", r.status_code == 403)

# List contracts
r = httpx.get(f"{BASE}/contracts", headers=auth_headers(admin_tok))
check("GET /contracts (admin)", r.status_code == 200 and r.json()["total"] >= 1, f"total={r.json().get('total')}")

# List with filter
r = httpx.get(f"{BASE}/contracts?jurisdiction=IN", headers=auth_headers(admin_tok))
check("GET /contracts?jurisdiction=IN", r.status_code == 200)

# Get single contract
if test_contract_id:
    r = httpx.get(f"{BASE}/contracts/{test_contract_id}", headers=auth_headers(sales_tok))
    check(f"GET /contracts/{test_contract_id}", r.status_code == 200)

    # Status endpoint
    r = httpx.get(f"{BASE}/contracts/{test_contract_id}/status", headers=auth_headers(sales_tok))
    check(f"GET /contracts/{test_contract_id}/status", r.status_code == 200 and "lifecycle_status" in r.json())

    # Update metadata
    r = httpx.patch(
        f"{BASE}/contracts/{test_contract_id}",
        headers=auth_headers(sales_tok),
        json={"counterparty_name": "Test Corp Updated"},
    )
    check("PATCH /contracts/{id} (sales updates own)", r.status_code == 200)

    # Viewer cannot update
    r = httpx.patch(
        f"{BASE}/contracts/{test_contract_id}",
        headers=auth_headers(viewer_tok),
        json={"counterparty_name": "Viewer hack"},
    )
    check("PATCH /contracts/{id} (viewer → 403)", r.status_code == 403)

# Invalid jurisdiction
r = httpx.post(
    f"{BASE}/contracts",
    headers=auth_headers(sales_tok),
    data={"title": "Bad", "jurisdiction": "MARS"},
    files={"file": ("b.pdf", io.BytesIO(b"%PDF"), "application/pdf")},
)
check("POST /contracts (invalid jurisdiction → 422)", r.status_code == 422)

# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 60)
print("FEATURE 3 — Workflow Engine")
print("=" * 60)

if test_contract_id:
    # Cannot submit without reviewer
    r = httpx.post(f"{BASE}/contracts/{test_contract_id}/submit-for-review", headers=auth_headers(sales_tok))
    check("POST submit-for-review (no reviewer → 422)", r.status_code == 422)

    # Get legal user id
    legal_users = httpx.get(f"{BASE}/auth/users/search?q=legal", headers=auth_headers(sales_tok)).json()
    legal_id = legal_users[0]["id"] if legal_users else None

    if legal_id:
        # Assign reviewer
        r = httpx.post(
            f"{BASE}/contracts/{test_contract_id}/reviewers",
            headers=auth_headers(sales_tok),
            json={"assignments": [{"user_id": legal_id, "review_order": 1}]},
        )
        check("POST /contracts/{id}/reviewers (assign legal)", r.status_code == 200)

        # Submit for review
        r = httpx.post(f"{BASE}/contracts/{test_contract_id}/submit-for-review", headers=auth_headers(sales_tok))
        check("POST submit-for-review (draft → review)", r.status_code == 200 and r.json()["lifecycle_status"] == "review")

        # Cannot submit again (already in review)
        r = httpx.post(f"{BASE}/contracts/{test_contract_id}/submit-for-review", headers=auth_headers(sales_tok))
        check("POST submit-for-review (review → review → 422)", r.status_code == 422)

        # Add a comment
        r = httpx.post(
            f"{BASE}/contracts/{test_contract_id}/comments",
            headers=auth_headers(legal_tok),
            json={"content": "Reviewed Section 4 — looks good.", "comment_type": "review_note"},
        )
        check("POST /contracts/{id}/comments", r.status_code == 201)

        # Get comments
        r = httpx.get(f"{BASE}/contracts/{test_contract_id}/comments", headers=auth_headers(sales_tok))
        check("GET /contracts/{id}/comments", r.status_code == 200 and len(r.json()) >= 1)

        # Legal approves review
        r = httpx.post(
            f"{BASE}/contracts/{test_contract_id}/reviewers/decision",
            headers=auth_headers(legal_tok),
            json={"decision": "approved", "comment": "All clauses verified."},
        )
        check("POST reviewers/decision (approved → auto-advances to approval)", r.status_code == 200 and r.json()["lifecycle_status"] == "approval")

        # Admin approves (→ pending_signature + auto eSign)
        r = httpx.post(
            f"{BASE}/contracts/{test_contract_id}/approve",
            headers=auth_headers(admin_tok),
            json={"comment": "Approved for signing."},
        )
        check("POST /contracts/{id}/approve (admin → pending_signature)", r.status_code == 200 and r.json()["lifecycle_status"] == "pending_signature")

        # Sales cannot approve (admin only)
        r2 = httpx.post(f"{BASE}/contracts/{test_contract_id}/approve", headers=auth_headers(sales_tok))
        check("POST approve (sales → 403)", r2.status_code == 403)

        # Mark executed
        r = httpx.post(f"{BASE}/contracts/{test_contract_id}/mark-executed", headers=auth_headers(sales_tok))
        check("POST mark-executed (pending_signature → executed)", r.status_code == 200 and r.json()["lifecycle_status"] == "executed")

    # Invalid transition (executed → review)
    if test_contract_id:
        r = httpx.post(f"{BASE}/contracts/{test_contract_id}/submit-for-review", headers=auth_headers(sales_tok))
        check("POST submit-for-review (executed → 422)", r.status_code == 422)

    # Terminate (admin only)
    r = httpx.post(f"{BASE}/contracts/{test_contract_id}/terminate", headers=auth_headers(admin_tok))
    check("POST terminate (admin)", r.status_code == 200 and r.json()["lifecycle_status"] == "terminated")

    r = httpx.post(f"{BASE}/contracts/{test_contract_id}/terminate", headers=auth_headers(sales_tok))
    check("POST terminate (sales → 403)", r.status_code == 403)

# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 60)
print("FEATURE 4 — eSign Integration")
print("=" * 60)

# Create a fresh contract for eSign testing
r = httpx.post(
    f"{BASE}/contracts",
    headers=auth_headers(sales_tok),
    data={
        "title": "eSign Test Contract",
        "contract_type": "NDA",
        "jurisdiction": "IN",
        "counterparty_name": "eSign Corp",
        "counterparty_email": "esign@corp.com",
        "governing_law": "Indian Contract Act 1872",
        "data_region": "ap-south-1",
    },
    files={"file": ("esign_test.pdf", io.BytesIO(b"%PDF-1.4 esign test"), "application/pdf")},
)
esign_contract_id = r.json().get("id") if r.status_code == 201 else None

if esign_contract_id and legal_id:
    # Assign reviewer + submit + review + admin approve to reach pending_signature
    httpx.post(f"{BASE}/contracts/{esign_contract_id}/reviewers",
               headers=auth_headers(sales_tok),
               json={"assignments": [{"user_id": legal_id, "review_order": 1}]})
    httpx.post(f"{BASE}/contracts/{esign_contract_id}/submit-for-review", headers=auth_headers(sales_tok))
    httpx.post(f"{BASE}/contracts/{esign_contract_id}/reviewers/decision",
               headers=auth_headers(legal_tok), json={"decision": "approved"})
    httpx.post(f"{BASE}/contracts/{esign_contract_id}/approve", headers=auth_headers(admin_tok))

    # Manual eSign send
    r = httpx.post(
        f"{BASE}/esign/{esign_contract_id}/send",
        headers=auth_headers(admin_tok),
        json={"signers": [{"email": "esign@corp.com", "name": "eSign Corp"}]},
    )
    check("POST /esign/{id}/send (mock mode)", r.status_code == 200 and r.json()["esign_status"] == "sent",
          f"envelope={r.json().get('esign_envelope_id','')[:30]}")

    # eSign status
    r = httpx.get(f"{BASE}/esign/{esign_contract_id}/status", headers=auth_headers(admin_tok))
    check("GET /esign/{id}/status", r.status_code == 200 and "envelope_id" in r.json())

    # Create external token
    r = httpx.post(
        f"{BASE}/esign/{esign_contract_id}/tokens",
        headers=auth_headers(admin_tok),
        json={"email": "counterparty@corp.com", "access_type": "sign", "ttl_days": 7},
    )
    check("POST /esign/{id}/tokens (create signing link)", r.status_code == 201)
    token_val = r.json().get("token", "") if r.status_code == 201 else ""

    # External view (no JWT)
    if token_val:
        r = httpx.get(f"{BASE}/esign/external/{token_val}")
        check("GET /esign/external/{token} (no JWT)", r.status_code == 200 and "title" in r.json())

        r = httpx.post(f"{BASE}/esign/external/{token_val}/sign")
        check("POST /esign/external/{token}/sign (counterparty)", r.status_code == 200 and r.json()["accepted"] is True)

    # Webhook — bad HMAC
    import hmac as hmac_mod, hashlib
    bad_payload = json.dumps({"envelopeId": "fake", "status": "completed"}).encode()
    r = httpx.post(f"{BASE}/esign/webhook/docusign",
                   content=bad_payload,
                   headers={"content-type": "application/json", "x-docusign-signature": "badsignature"})
    check("POST /esign/webhook/docusign (bad HMAC → 403)", r.status_code == 403)

# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 60)
print("FEATURE 5 — Search")
print("=" * 60)

r = httpx.get(f"{BASE}/search?q=Acme", headers=auth_headers(sales_tok))
check("GET /search?q=Acme (FTS)", r.status_code == 200 and r.json()["total"] >= 1, f"total={r.json().get('total')}")

r = httpx.get(f"{BASE}/search?q=Kapoor", headers=auth_headers(sales_tok))
check("GET /search?q=Kapoor (FTS)", r.status_code == 200 and r.json()["total"] >= 1)

r = httpx.get(f"{BASE}/search/repository?jurisdiction=IN", headers=auth_headers(sales_tok))
check("GET /search/repository?jurisdiction=IN", r.status_code == 200 and r.json()["total"] >= 1,
      f"total={r.json().get('total')}")

r = httpx.get(f"{BASE}/search/repository?jurisdiction=EU", headers=auth_headers(sales_tok))
check("GET /search/repository?jurisdiction=EU", r.status_code == 200 and r.json()["total"] >= 1)

r = httpx.get(f"{BASE}/search/repository?lifecycle_status=executed", headers=auth_headers(sales_tok))
check("GET /search/repository?lifecycle_status=executed", r.status_code == 200 and r.json()["total"] >= 1)

r = httpx.get(f"{BASE}/search/repository?contract_type=NDA", headers=auth_headers(sales_tok))
check("GET /search/repository?contract_type=NDA", r.status_code == 200 and r.json()["total"] >= 1)

r = httpx.get(f"{BASE}/search/repository?q=Acme&jurisdiction=IN", headers=auth_headers(sales_tok))
check("GET /search/repository?q=Acme&jurisdiction=IN (hybrid)", r.status_code == 200 and r.json()["total"] >= 1)

r = httpx.get(f"{BASE}/search?q=zzznomatch999", headers=auth_headers(sales_tok))
check("GET /search?q=zzznomatch (no results)", r.status_code == 200 and r.json()["total"] == 0)

r = httpx.get(f"{BASE}/search/repository/export?jurisdiction=IN", headers=auth_headers(sales_tok))
check("GET /search/repository/export (CSV stream)", r.status_code == 200 and "text/csv" in r.headers.get("content-type",""))

r = httpx.get(f"{BASE}/search?q=Acme")
check("GET /search (no token → 401)", r.status_code == 401)

# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 60)
print("FEATURE 6 — Audit Trail")
print("=" * 60)

# Per-contract audit log
r = httpx.get(f"{BASE}/audit/contracts/1", headers=auth_headers(admin_tok))
check("GET /audit/contracts/1 (admin)", r.status_code == 200 and r.json()["total"] >= 1,
      f"entries={r.json().get('total')}")

r = httpx.get(f"{BASE}/audit/contracts/1", headers=auth_headers(sales_tok))
check("GET /audit/contracts/1 (sales — owner access)", r.status_code == 200)

r = httpx.get(f"{BASE}/audit/contracts/1", headers=auth_headers(viewer_tok))
check("GET /audit/contracts/1 (viewer — no access → 403/404)", r.status_code in (403, 404))

# Full system audit log — admin only
r = httpx.get(f"{BASE}/audit", headers=auth_headers(admin_tok))
check("GET /audit (admin)", r.status_code == 200 and r.json()["total"] >= 1, f"entries={r.json().get('total')}")

r = httpx.get(f"{BASE}/audit", headers=auth_headers(sales_tok))
check("GET /audit (sales → 403)", r.status_code == 403)

r = httpx.get(f"{BASE}/audit", headers=auth_headers(viewer_tok))
check("GET /audit (viewer → 403)", r.status_code == 403)

r = httpx.get(f"{BASE}/audit")
check("GET /audit (no token → 401)", r.status_code == 401)

# Verify audit entries written for test contract
if test_contract_id:
    r = httpx.get(f"{BASE}/audit/contracts/{test_contract_id}", headers=auth_headers(admin_tok))
    entries = r.json()["items"] if r.status_code == 200 else []
    actions = [e["action"] for e in entries]
    check(f"Audit entries for test contract", len(entries) >= 5, f"{len(entries)} entries")
    check("  → 'created' entry exists", any("created" in a for a in actions))
    check("  → lifecycle transition entries exist", any("lifecycle:" in a for a in actions))
    check("  → review_decision entry exists", any("review_decision" in a for a in actions))

# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 60)
print("FINAL RESULTS")
print("=" * 60)
passed = [r for r in results if PASS in r[0]]
failed = [r for r in results if FAIL in r[0]]
print(f"\n  Total : {len(results)}")
print(f"  Passed: {len(passed)}")
print(f"  Failed: {len(failed)}")

if failed:
    print("\nFailed tests:")
    for tag, name, detail in failed:
        print(f"  {tag}  {name}" + (f"  ({detail})" if detail else ""))

# Clean up — delete test contracts
if test_contract_id:
    httpx.delete(f"{BASE}/contracts/{test_contract_id}", headers=auth_headers(admin_tok))
if esign_contract_id:
    httpx.delete(f"{BASE}/contracts/{esign_contract_id}", headers=auth_headers(admin_tok))
print("\nTest contracts cleaned up.")
