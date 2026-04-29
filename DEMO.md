# CMS — Client Demo Plan

## Context

The CMS is fully built and all 62 API tests pass. This plan is a step-by-step client demo script covering all 6 features using the seeded demo data. The goal is a live walkthrough in the browser that tells the story of a contract going from draft → executed, demonstrating roles, workflow, eSign, search, and audit trail.

**Demo URLs:**
- Frontend: http://localhost:5173
- Backend API docs: http://localhost:8000/docs

**Demo accounts:**
| Email | Password | Role | Persona |
|-------|----------|------|---------|
| sales@demo.com | sales123 | editor | Priya — creates contracts |
| legal@demo.com | legal123 | editor | Rahul — Legal Counsel, reviews |
| admin@demo.com | admin123 | admin | Aditya — final approver |
| viewer@demo.com | viewer123 | viewer | Rohan — read-only stakeholder |

---

## Pre-Demo Checklist

Before presenting, run these two commands and confirm both are running:
```bash
# Terminal 1
cd backend && venv/bin/uvicorn app.main:app --reload

# Terminal 2
cd frontend && npm run dev
```
Open http://localhost:5173 in browser, logged out, ready to start.

---

## Demo Script — Step by Step

---

### Step 1 — The Problem (30 seconds, no screen needed)

> "Today, contracts live in email threads and spreadsheets. No one knows which version is current, there's no audit trail, and renewals get missed. This CMS solves that with a tracked, role-based workflow from draft to signature."

---

### Step 2 — Dashboard Overview (login as Sales)

**Login:** sales@demo.com / sales123

**What to show:**
- The 7 status cards across the top — click "In Review" → filters contracts list live
- The **"Expiring within 30 days"** panel → point to **Employment Contract — Anjali Sharma** expiring in ~22 days (highlighted red)
- Recent contracts panel

**Talking point:** "As soon as a contract is within 30 days of expiry, it surfaces here. Nothing slips through."

---

### Step 3 — Contract List + Filters (Feature 2 — Contract Upload)

**Navigate to:** /contracts

**What to show:**
- Total count in header
- Filter by **Jurisdiction = IN** → 3 contracts appear (NDA, Vendor, Employment)
- Filter by **Type = NDA** → 1 result
- Clear filters → all contracts back
- Point out the **Upload contract** button (only visible to Sales/Admin, not Viewer)

**Talking point:** "Every contract has a jurisdiction tag. Indian contracts go to Leegality for eSign. EU/US contracts go to DocuSign. That routing is automatic."

---

### Step 4 — Upload a New Contract (Feature 2 — live demo)

**Click:** + Upload contract

**Fill in the form:**
- File: any PDF from your machine
- Title: "Demo NDA — Client Presentation"
- Type: NDA
- Jurisdiction: IN
- Counterparty: Demo Client Ltd
- Counterparty email: client@demo.com
- Governing law: Indian Contract Act 1872
- Data region: ap-south-1
- Expiry: 1 year from today

**Click Upload** → redirects to contract detail page

**What to show on detail page:**
- Status badge = **draft**
- Metadata panel showing all fields
- Audit trail on the right: first entry — "📄 Contract created"

**Talking point:** "The moment a contract is created, the audit trail starts. Every single action from here is logged with user and timestamp."

---

### Step 5 — Assign Reviewer + Submit for Review (Feature 3 — Workflow)

**Still on the new contract's detail page (logged in as Sales):**

1. In the **Assign Legal Reviewer** box, type "rahul" → select Rahul (Legal Counsel)
2. Audit trail updates: "👥 Reviewers assigned"
3. Click **Submit for review** → status changes to **review**
4. Audit trail: "🔄 draft→review"

**Talking point:** "Sales can't approve their own contracts. They assign Legal and submit. The system enforces the separation of duties."

---

### Step 6 — Legal Review + Comment (Feature 3 — Workflow)

**Open new incognito tab, login as:** legal@demo.com / legal123

**Navigate to:** the same contract (click Contracts → find "Demo NDA")

**What to show:**
- Actions panel now shows **Approve review** and **Reject review** (not visible to Sales)
- Add a comment: "Reviewed all clauses. Section 3 updated per standard template."
- Click **Approve review** → status auto-advances to **approval**
- Audit trail: "✅ Reviewer approved" + "🔄 review→approval"

**Talking point:** "When Legal approves, the contract automatically moves to Admin for final sign-off. No manual handoff needed."

---

### Step 7 — Admin Final Approval + eSign Auto-Trigger (Feature 4 — eSign)

**Switch back to first tab, login as:** admin@demo.com / admin123

**Navigate to:** the same contract

**What to show:**
- Actions panel shows **Approve** and **Reject** (admin-only buttons)
- Click **Approve** → status changes to **pending_signature**
- Audit trail immediately shows two new entries:
  - "🔄 approval→pending_signature"
  - "✉️ Sent for eSign" — Provider: leegality, envelope ID generated
- Point to the Details panel: eSign provider = leegality, eSign status = sent

**Talking point:** "Admin approval automatically triggers Leegality for IN contracts, DocuSign for EU/US. No one has to remember to send it — it's coupled to the approval step. In mock mode we generate a real envelope ID without hitting the live API."

---

### Step 8 — Audit Trail Deep Dive (Feature 6 — Audit Trail)

**Still on the contract detail page:**

Scroll to the right panel and walk through each audit entry:
1. 📄 Contract created
2. 👥 Reviewers assigned
3. 🔄 draft → review
4. ✅ Reviewer approved
5. 🔄 review → approval
6. ✅ Admin approved
7. 🔄 approval → pending_signature
8. ✉️ Sent for eSign

**Then show the pre-seeded NDA (Contract #1)** which has the complete 10-entry journey including:
- 🖊️ Signed by counterparty (webhook)
- 🔄 pending_signature → executed

**Talking point:** "This is the immutable audit trail. Every entry is written in the same database transaction as the action — if the action fails, the audit entry disappears too. It's compliant by design."

**Switch to admin AuditPage (/audit):**
- Show the full system log across all contracts
- Only Admin can see this — Sales and Legal can only see logs for their own contracts

---

### Step 9 — Search (Feature 5 — Search)

**Navigate to:** /search (still logged in as Sales — Priya)

**Demo sequence:**
1. Type "Acme" → NDA with Acme Corp appears (FTS ranked by relevance)
2. Type "CloudBase" → SLA appears
3. Clear text → select **Jurisdiction = IN** → 3 IN contracts
4. Select **Type = NDA + Jurisdiction = IN** → 1 result
5. Type "Kapoor" + **Jurisdiction = IN** → hybrid mode — FTS + SQL filter combined

**Talking point:** "Search uses FTS5 — the same relevance algorithm as search engines. It searches across title, description, counterparty, type, and governing law simultaneously. You can combine it with any filter."

**Then switch to Legal tab (Rahul) → navigate to /search:**
- Type "Acme" → NDA appears (Rahul is assigned reviewer on it)
- Type "Kapoor" → Vendor Agreement appears (Rahul is reviewer)
- Type "Anjali" → **no result** — Rahul is not assigned to the Employment Contract
- Type "Nexus" → **no result** — Rahul is not assigned to the Partnership Agreement

**Talking point:** "Search is access-scoped. Rahul is a reviewer on 7 of 9 contracts, so he sees those 7. The Employment and Partnership contracts he was never assigned to — even searching by name returns nothing. The filter runs at the SQL layer, not just in the UI."

**Optionally switch to Viewer tab (Rohan) → navigate to /search:**
- Type anything → 0 results
- "Rohan has no ownership and no assignments — search returns nothing regardless of what he types."

---

### Step 10 — Viewer Role (RBAC)

**Open incognito tab, login as:** viewer@demo.com / viewer123

**What to show:**
- Dashboard: same overview, no Upload button
- Contracts list: no Upload button
- Contract detail: no Actions panel, no Assign Reviewer box
- Navigation: no Audit link (admin-only)
- Try to navigate to /audit → redirected

**Talking point:** "Rohan is a Finance stakeholder. He can see everything, track status, but can't change anything. RBAC is enforced at the API level, not just in the UI — if he tried calling the API directly, he'd get a 403."

---

### Step 11 — Expiry Alert (Bonus — 1 minute)

**Navigate to Dashboard → click the "Anjali Sharma" contract in the Expiring panel**

- Show the detail page: expiry in ~22 days, highlighted red
- Show the audit trail: the full employment contract lifecycle

**Talking point:** "Any contract within 30 days of expiry surfaces on every user's dashboard. Legal teams see this the moment they log in."

---

## Demo Flow Summary (total ~15 minutes)

| Step | Feature | Time |
|------|---------|------|
| 1 | Problem statement | 0:30 |
| 2 | Dashboard | 1:30 |
| 3 | Contract list + filters | 1:30 |
| 4 | Upload new contract | 2:00 |
| 5 | Assign reviewer + submit | 1:30 |
| 6 | Legal review + comment | 2:00 |
| 7 | Admin approve + eSign auto-trigger | 2:00 |
| 8 | Audit trail deep dive | 2:00 |
| 9 | Search | 1:30 |
| 10 | Viewer RBAC | 1:00 |
| 11 | Expiry alert | 0:30 |

---

## What's Been Fixed

All known issues are resolved. The demo is ready to present clean.

| Feature | Fix Applied |
|---------|-------------|
| Reviewer shows "Rahul" not "User #3" | `reviewer_name` added to status endpoint via User JOIN |
| Comment shows "Priya" not "User #2" | `user_name` added to `get_comments()` via User JOIN |
| Search scoped by access | `_apply_access_filter()` in search_service — same 5-grant hierarchy as RBAC |
| Download PDF button | `GET /contracts/{id}/download` endpoint + button on contract detail page |
| Audit trail clean | `since` filter scopes audit log to contract's own lifetime, prevents stale entries from recycled IDs |

---

## Seeded Contracts Reference

| # | Title | Status | Type | Jurisdiction | Counterparty |
|---|-------|--------|------|--------------|--------------|
| 1 | NDA with Acme Corp | executed | NDA | IN | Acme Corp |
| 2 | Master Services Agreement — TechFlow GmbH | pending_signature | MSA | EU | TechFlow GmbH |
| 3 | SLA — CloudBase Inc | approval | SLA | US | CloudBase Inc |
| 4 | Vendor Agreement — Kapoor Supplies | review | Vendor | IN | Kapoor Supplies Pvt Ltd |
| 5 | Statement of Work — Phase 2 Development | draft | SOW | GLOBAL | BuildRight Studios |
| 6 | Employment Contract — Anjali Sharma | executed | Employment | IN | Anjali Sharma (**expiring ~22 days**) |
| 7 | Partnership Agreement — Nexus Ventures | expired | Partnership | APAC | Nexus Ventures |
