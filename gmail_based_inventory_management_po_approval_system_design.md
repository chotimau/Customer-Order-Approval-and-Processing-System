# Gmail-Based Inventory Management & Purchase Order (PO) Acceptance System

**Language / Stack:** Python 3.11+ (FastAPI, SQLAlchemy 2.0, PostgreSQL, Gmail API)  
**Primary Goal:** Automate the existing Dept A → Dept A Lead → Dept B → Management PO approval workflow so managers can review, selectively approve/reject, and clear single or batched purchase orders directly from their phones via email—with zero portal login required.

---

## 1. Tech Stack

| Layer | Recommended Choice | Rationale |
| :--- | :--- | :--- |
| **Backend & API** | **FastAPI** (Python 3.11+) | Async endpoints, automatic OpenAPI docs, strict Pydantic validation for POs and batch decisions. |
| **ORM & Migrations** | **SQLAlchemy 2.0** + **Alembic** | Explicit state transitions, row-level locking (`SELECT ... FOR UPDATE`), versioned schema changes. |
| **Database** | **PostgreSQL** (SQLite for local dev) | Reliable ACID transactions, immutable audit trails, unique constraints on single-use approval nonces. |
| **Background Queue** | **Celery + Redis** (or DB-backed queue for MVP) | Retries Gmail sends, groups pending POs into digests, handles token expiration reminders without blocking HTTP requests. |
| **Email Transport** | **Gmail API** (`google-api-python-client` + OAuth2) | Secure alternative to SMTP app passwords for company Gmail accounts; supports mobile-safe HTML templates. |
| **Security & Tokens** | **HMAC-SHA256** (or signed JWTs) + `secrets` | Short-lived, single-use tokens for zero-login mobile approval links; constant-time signature verification. |
| **Internal Web GUI** | **Jinja2 + HTMX + Tailwind CSS** | Server-rendered forms for Dept A/B/Leads with minimal JavaScript overhead. |
| **Mobile Approval View** | **Jinja2 + Tailwind CSS** (served by FastAPI) | Zero-login, touch-friendly checklist page opened from the email's **Review Batch** button. |
| **Vendor Dispatch** | **Email/PDF** (`WeasyPrint` or `ReportLab`) / Webhook | Automatically generates PO PDFs or dispatch payloads once a PO reaches `PO_APPROVED`. |

---

## 2. System Architecture

```text
+-------------------+       +-------------------+       +-------------------+
|   Dept A User     |       |   Dept A Lead     |       |   Dept B User     |
|  (Create Request) |       |  (Approve Req)    |       | (Validate & PO)   |
+---------+---------+       +---------+---------+       +---------+---------+
          |                           |                           |
          +---------------------------+---------------------------+
                                      | HTTPS
                                      v
+---------------------------------------------------------------------------+
|                        FastAPI Web & Action Server                        |
|  - Internal Portal (Requests, Validation, PO Builder, Audit Logs)         |
|  - Token Action Endpoints: GET /approve/batch/{token}, POST /decide/...   |
+------------------+------------------------------------+-------------------+
                   |                                    |
        SQL/ACID   |                                    | Enqueue jobs
                   v                                    v
+------------------+------------------+   +-------------+-------------+
|            PostgreSQL               |   |     Worker / Scheduler    |
|  requests, purchase_orders,         |   |  - Build HTML PO digest   |
|  approval_batches, approval_tokens, |   |  - Send via Gmail API     |
|  audit_logs, vendor_dispatches      |   |  - Expire stale tokens    |
+-------------------------------------+   +-------------+-------------+
                                                        |
                                                        v Gmail API
                                          +-------------+-------------+
                                          |   Management Gmail Inbox  |
                                          |   (Desktop & Phone)       |
                                          +-------------+-------------+
                                                        | Tap link (no login)
                                                        v
                                          +-------------+-------------+
                                          |  Mobile Batch Review Page |
                                          |  Approve some / Reject    |
                                          |  some + optional reason   |
                                          +---------------------------+
```

---

## 3. End-to-End Workflow & State Logic

### Lifecycle Stages
1. **`REQ_DRAFT` / `REQ_PENDING_LEAD`** — Dept A submits an inventory request (`name`, `weight`, `price`, `amount`, `date`, notes).
2. **`REQ_LEAD_APPROVED`** — Dept A Lead clears the request (can optionally reuse the same email-approval flow).
3. **`REQ_B_VALIDATED`** — Dept B verifies stock, specifications, and pricing, then generates one or more **Purchase Orders (POs)**.
4. **`PO_PENDING_APPROVAL`** — System groups ready POs into an `approval_batch`, creates a signed single-use token, and sends a digest email to management via Gmail API.
5. **Decision (via Mobile Batch Page or Internal Portal)**:
   * **`PO_APPROVED`** — Locked in DB; triggers vendor dispatch job (`SENT_TO_VENDOR`).
   * **`PO_REJECTED`** — Locked in DB; stores rejection reason; routes back to Dept B/A for revision.
   * **Partial Batch** — Selected PO IDs become `PO_APPROVED`, rejected PO IDs become `PO_REJECTED`, and skipped items remain `PO_PENDING_APPROVAL`.
6. **`EXPIRED`** — If the token TTL passes before action, the token is invalidated and a fresh digest can be re-sent from the portal.

### Guardrails & Edge-Case Logic
* **Link Prefetching / Email Scanner Protection:** Corporate email gateways often issue `GET` requests to scan links. `GET /approve/batch/{token}` **never** mutates database state; it only renders the mobile checklist. State changes happen strictly on `POST`.
* **Idempotency & Concurrency:** Decision updates run inside a DB transaction using `SELECT ... FOR UPDATE` on `purchase_orders`. If a PO is already decided, the UI displays its existing final state instead of overwriting it.
* **Single-Use & Hashed Tokens:** Store `token_hash` (SHA-256 of the raw token, never the raw secret), `expires_at`, `used_at`, and `approver_email`.
* **Vendor Dispatch Idempotency:** Track `sent_to_vendor_at` on each PO so background job retries never send duplicate orders to vendors.
* **Immutable Audit Trail:** Every state change writes a row to `audit_logs` (`actor_email`, `channel`: `EMAIL_BATCH` | `PORTAL`, `before_status`, `after_status`, `reason`, `ip_hash`, `timestamp`).

---

## 4. Core Functionalities

* **Request & Validation Management:** Dept A request submission, Dept A Lead sign-off, Dept B validation, multi-PO creation from validated requests.
* **Batch Email Digest Builder:** Group POs by department/approver/urgency; render inline-CSS HTML tables displaying `weight`, `price`, `amount`, `date`, `name`, line totals, and batch total.
* **Zero-Login Partial Batch Approval:** Tap the email link on mobile, toggle each PO between **Approve**, **Reject** (with required/optional reason), or **Skip**, and submit in one tap.
* **Single-Item Quick Action (Optional):** Support single-PO urgent emails with a clean one-screen confirm/reject landing page.
* **Post-Decision Automation:** Auto-generate PO PDF/email to vendor upon approval; notify Dept B & Dept A upon rejection; allow resending expired digests.
* **Observability & Audit:** Filterable audit log viewer, failed-email retry queue, and resend controls.

---

## 5. Python Module Structure

```text
inventory_approval/
├── alembic/                        # DB migrations
├── app/
│   ├── main.py                     # FastAPI app, routers, middleware
│   ├── config.py                   # Env settings (DB, Gmail, HMAC secret, TTL)
│   ├── database.py                 # SQLAlchemy engine, SessionLocal, Base
│   ├── models/
│   │   ├── request.py              # Department requests
│   │   ├── purchase_order.py       # POs & status enums
│   │   ├── approval.py             # ApprovalBatch, ApprovalBatchItem, ApprovalToken
│   │   └── audit.py                # AuditLog
│   ├── schemas/                    # Pydantic request/response schemas
│   ├── services/
│   │   ├── workflow_service.py     # State machine & transition guards
│   │   ├── token_service.py        # Sign, verify, hash, expire tokens
│   │   ├── email_builder.py        # Inline-CSS HTML & plain-text email builder
│   │   ├── gmail_client.py         # OAuth2 Gmail API wrapper
│   │   ├── decision_service.py     # Transactional batch apply + row locking
│   │   └── vendor_service.py       # Post-approval PDF/email dispatch
│   ├── routers/
│   │   ├── portal.py               # Internal Dept A / Lead / Dept B routes
│   │   ├── approvals.py            # Zero-login batch GET & POST routes
│   │   └── health.py               # Ops & health checks
│   ├── templates/
│   │   ├── email/po_digest.html    # Mobile-safe inline CSS email template
│   │   ├── mobile/batch_review.html# Touch-friendly mobile checklist UI
│   │   └── portal/                 # Requests, PO staging, audit views
│   └── workers/
│       └── tasks.py                # Async email sending, retries, vendor dispatch
├── tests/                          # Unit, token, & concurrency tests
└── pyproject.toml
```

---

## 6. Database Schema (Core Tables)

* **`requests`**: `id`, `dept_a_user`, `lead_email`, `lead_status`, `dept_b_validator`, `validated_at`, `created_at`.
* **`purchase_orders`**: `id`, `request_id` (FK), `po_number` (unique), `name`, `weight`, `price`, `amount`, `order_date`, `vendor_email`, `status`, `rejection_reason`, `decided_by`, `decided_at`, `sent_to_vendor_at`, `version`.
* **`approval_batches`**: `id`, `approver_email`, `status` (`OPEN`, `PARTIALLY_DECIDED`, `COMPLETED`, `EXPIRED`), `expires_at`, `created_at`.
* **`approval_batch_items`**: `batch_id` (FK), `po_id` (FK), `decision` (`PENDING`, `APPROVED`, `REJECTED`, `SKIPPED`).
* **`approval_tokens`**: `id`, `batch_id` (FK), `token_hash` (unique), `expires_at`, `used_at`, `created_at`.
* **`audit_logs`**: `id`, `entity_type`, `entity_id`, `action`, `channel`, `actor_email`, `payload_json`, `created_at`.

---

## 7. GUI & UX Blueprint

### A. Gmail Digest Email (Mobile-Safe HTML)
* **Subject:** `[Action Required] 3 Purchase Orders Ready for Approval (Batch #B-104)`
* **Header:** Approver name, batch ID, expiration timestamp.
* **Summary Table / Cards:** `Name` | `Weight` | `Amount` | `Price` | `Date`.
* **Primary Call-to-Action Button:** **Review & Select Orders on Phone** (opens `/approve/batch/{token}`).
* **Footer:** Clear notice that links expire after TTL and require no portal login.

### B. Mobile Batch Approval Page (`/approve/batch/{token}`)
* **Top Bar:** `Batch #B-104` + remaining count (`3 pending`).
* **Per-PO Card (Touch-Friendly):**
  * Title: `PO-2026-089 — Industrial Valves` + subtotal (`$4,200.00`).
  * Specs: `Weight: 120 kg` · `Amount: 30` · `Date: 2026-12-22`.
  * Segmented Control: `[ Approve ]` `[ Reject ]` `[ Skip ]`.
  * Conditional Input (shown when `Reject` is selected): `Rejection reason`.
* **Sticky Bottom Bar:** Quick `Approve All` helper + **Submit Decisions** button.
* **Confirmation Screen:** Summarizes exact final status per PO and confirms vendor dispatch queueing.

### C. Internal Web Portal (Dept A / Lead / Dept B)
* **Requests Queue:** Filter by `Dept A`, `Lead Pending`, `Dept B Validating`; one-click **Generate POs**.
* **PO Staging & Dispatch:** Select multiple ready POs → **Send Email Digest to Management**; view batch delivery status and **Resend Link**.
* **Audit & Exceptions:** Search by PO number, approver email, or rejection reason; inspect full immutable history.

---

## 8. Recommended Build Order

1. **Data Model & State Machine:** Implement SQLAlchemy models, Alembic migrations, and `workflow_service.py` with tests covering valid and invalid state transitions.
2. **Security & Mobile Batch Flow:** Build `token_service.py`, `GET/POST /approve/batch/{token}`, and `mobile/batch_review.html`.
3. **Gmail API Integration:** Connect `email_builder.py` and `gmail_client.py` to a test inbox/sandbox account.
4. **Internal Portal & Vendor Dispatch:** Build Dept A/B/Lead portal screens, audit viewer, and idempotent vendor dispatch tasks.