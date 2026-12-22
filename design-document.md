# Email-Based Inventory Approval System — Design Document

Version 1.0 — design only, before coding.

Read this with [project-brief.md](project-brief.md). This document covers: goals, roles, workflow, architecture, technology stack, data model, logic, email design, screen design (GUI), modules, security, and build order.

---

## 1. Goal and scope

**Main goal:** A department lead can approve or reject purchase requests from an email on a phone. No login. When the lead approves or rejects, the database changes at once, the same way it would if the lead had used the web system.

**In scope (version 1):**
- Web app for staff to create requests, validate them, and view status.
- Email approval for every management decision, with per-item Approve/Reject.
- Purchase order (PO) generation after Department B validation.
- Automatic email to the vendor after final approval.
- Audit trail of every action.

**Out of scope (version 1):**
- Mobile app (email and the web pages work on a phone).
- Live stock counting or warehouse scanning.
- Accounting or payment integration.
- Old-system data migration (can be added later).

---

## 2. Roles and permissions

| Role | What they do | Needs login? |
|---|---|---|
| Requester (Department A staff) | Create purchase requests, view own requests | Yes |
| Department A Lead | Approve or reject requests from Department A | No, by email (web optional) |
| Department B Validator | Check prices, weight, and details; confirm the request is valid | Yes (or by email, optional) |
| Department B Lead | Approve or reject the generated PO | No, by email (web optional) |
| Vendor | Receive the approved PO by email | No |
| Admin | Manage users, departments, vendors, email settings; view audit log | Yes |

**Rule:** Every user has one or more roles. An approval link in an email is tied to one approver and one item. The link works even if the approver is not logged in.

---

## 3. Main workflow

### 3.1 Current flow (from your notes)
```
Department A person -> request -> Dept A Lead (login, accept)
-> Dept B (check, validate) -> PO generated
-> Dept B Lead (login, approve) -> Vendor
```

### 3.2 New flow
```
Requester          Dept A Lead            Dept B Validator       Dept B Lead            Vendor
   |                   |                        |                      |                    |
   | 1. Create request |                        |                      |                    |
   |------------------>|                        |                      |                    |
   |                   | 2. Email with          |                      |                    |
   |                   |    Approve/Reject      |                      |                    |
   |                   |<?----------------------|                      |                    |
   |                   | 3. Tap Approve         |                      |                    |
   |                   |----------------------->|                      |                    |
   |                   |    (status updated)    |                      |                    |
   |                   |                        | 4. Validate details  |                    |
   |                   |                        |    (web or email)    |                    |
   |                   |                        |--------------------->|                    |
   |                   |                        |   5. PO generated    |                    |
   |                   |                        |                      | 6. Email with PO   |
   |                   |                        |                      |    Approve/Reject  |
   |                   |                        |                      |<?------------------|
   |                   |                        |                      | 7. Tap Approve     |
   |                   |                        |                      |------------------->|
   |                   |                        |                      |   8. PO email sent |
   |                   |                        |                      |    to vendor       |
```

### 3.3 Request status list

| Status | Meaning | Who acts next |
|---|---|---|
| DRAFT | Created, not submitted | Requester |
| PENDING_A_LEAD | Waiting for Department A Lead | Dept A Lead (email) |
| PENDING_B_VALIDATION | Approved by A Lead; waiting for Department B check | Dept B Validator (web) |
| PENDING_B_LEAD | PO generated; waiting for Department B Lead | Dept B Lead (email) |
| APPROVED | Final approval done | System sends PO to vendor |
| SENT_TO_VENDOR | PO emailed to vendor | Vendor |
| REJECTED | Rejected at any step | Requester (can edit and resubmit as a new request) |
| CANCELLED | Requester cancelled before final approval | Nobody |

**Status rules:**
- A request can move only forward (or to REJECTED/CANCELLED). No backward moves.
- A decision on a request in the wrong status is refused with a clear message ("This request was already approved by another link").
- A rejected request keeps the reason and the stage where it was rejected.
- The requester can copy a rejected request and submit it again. A new request ID is made.

---

## 4. Architecture

### 4.1 High-level view (layers)
```
+-----------------------------------------------------------------------+
|                          USERS (phone / desktop)                      |
|  Staff browser   |   Approver email client   |   Vendor email client  |
+--------+---------------------+---------------------------+------------+
         | HTTPS               | HTTPS (link click)        |
         v                     v                           |
+-----------------------------------------------------------------------+
|                         WEB LAYER (Flask / FastAPI)                   |
|  - Staff pages (login, dashboard, create request, validate, admin)   |
|  - Public action pages (/a/<token> confirm page, /result page)        |
|  - JSON API (optional, for future mobile app)                        |
+----------------+--------------------------------+---------------------+
                 |                                |
                 v                                v
+-------------------------------+   +-----------------------------------+
|       SERVICE LAYER           |   |        EMAIL SERVICE              |
|  RequestService               |   |  - Render HTML email (Jinja)      |
|  ApprovalService              |-->|  - Send by SMTP or email API      |
|  PurchaseOrderService         |   |  - Log every sent/failed email    |
|  TokenService (signed links)  |   |  - Retry failed sends             |
|  UserService / AuditService   |   +-----------------------------------+
+---------------+---------------+                       |
                |                                       v
                v                               +---------------+
+-------------------------------+               | Email provider|
|        DATA LAYER             |               | (SMTP / API)  |
|  SQLAlchemy ORM + migrations  |               +---------------+
|  SQLite (dev) / Postgres (prod)|
+-------------------------------+
                ^
                | runs every minute
+-------------------------------+
|      SCHEDULER / WORKER       |
|  - Send queued emails         |
|  - Build batch approval emails|
|  - Expire old tokens          |
|  - Send reminders             |
+-------------------------------+
```

**Key idea:** The email link does not change data when it is opened. It opens a small confirmation page. The page shows the order details and one "Confirm" button. The button sends a POST request. Only then does the system change the database. This protects against email scanners that open links by themselves.

### 4.2 Deployment (simple, one server)
```
Internet -> Nginx (HTTPS) -> Gunicorn (Flask app, 2-4 workers) -> SQLite or Postgres
                                         |
                                         +-> Scheduler process (APScheduler)
                                         +-> Email provider (SMTP or API)
```
- One small cloud server is enough for version 1.
- HTTPS is required. Links in emails must use the public HTTPS address.
- Use environment variables (`.env`) for secrets. Never put secrets in code.

---

## 5. Technology stack

| Part | Choice | Why | Alternative |
|---|---|---|---|
| Language | Python 3.12 | You must use Python; current stable version | — |
| Web framework | Flask 3 | Small, easy to learn, many examples, good for interns | FastAPI (if you want an API-first design) |
| Templates | Jinja2 (comes with Flask) | Server-rendered pages; also used for emails | — |
| Database (dev) | SQLite | Zero setup, a single file, easy to test | — |
| Database (prod) | PostgreSQL 16 | Safe for many users at the same time | — |
| ORM | SQLAlchemy 2 + Alembic | Models in Python; Alembic tracks table changes | — |
| Auth | Flask-Login + hashed passwords (Werkzeug or passlib) | Standard session login for staff pages | — |
| Signed links | itsdangerous | Comes with Flask; signs tokens with a secret key | PyJWT |
| Email send | SMTP with `smtplib` for dev; provider API for prod | Works with a company mail account or a service | SendGrid, Mailgun, Postmark, Amazon SES |
| Scheduler | APScheduler | Runs inside the app process; simple | Celery + Redis (only if traffic grows) |
| Forms | Flask-WTF | Built-in form validation and CSRF protection (blocks fake form posts) | — |
| Testing | pytest | Simple tests for the status flow and token rules | — |
| Styling | Bootstrap 5 (local file, no CDN needed) | Clean pages fast, mobile-friendly | Tailwind CSS |
| Config | python-dotenv | Load settings from `.env` | — |
| Server | Gunicorn + Nginx | Standard way to run Flask in production | — |

**Email choice note:** For learning, use a test account. Gmail SMTP with an app password works for small tests, but has daily limits. For real use, use a transactional email service (SendGrid, Mailgun, Postmark, or Amazon SES) with a proper "from" address like `approvals@yourcompany.com`. Check with your manager which one the company allows. Keep the email code behind one interface, so you can change the provider without changing other code.

**No frontend framework in version 1.** Server-rendered HTML is enough. The approval happens in the email and on one simple page. This keeps the project small and easy to finish.

---

## 6. Data model (database design)

### 6.1 Tables

**departments**
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| name | text | e.g. "Department A" |
| code | text unique | e.g. "A", "B" |

**users**
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| name | text | |
| email | text unique | Used for login and for approval emails |
| password_hash | text | Null for users who only act by email |
| department_id | int FK -> departments | |
| role | text | requester, a_lead, b_validator, b_lead, admin |
| is_active | bool | Inactive users get no emails |

**vendors**
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| name | text | |
| email | text | Receives the approved PO |
| is_active | bool | |

**purchase_requests**
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| code | text unique | Human-friendly, e.g. PR-2026-0001 |
| title | text | Short name of the request |
| requester_id | int FK -> users | |
| department_id | int FK -> departments | |
| vendor_id | int FK -> vendors | Null until chosen or validated |
| status | text | See status list |
| total_amount | numeric(14,2) | Sum of item amounts; calculated |
| currency | text | e.g. "USD" |
| needed_by | date | Date the items are needed |
| note | text | Optional |
| rejection_reason | text | Null unless rejected |
| rejected_stage | text | Stage where it was rejected |
| created_at / updated_at | timestamp | UTC |
| version | int | For safe updates (see 7.5) |

**request_items**
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| request_id | int FK -> purchase_requests | |
| name | text | Item name |
| description | text | Optional |
| quantity | numeric(12,3) | |
| unit | text | kg, pcs, box, etc. |
| weight | numeric(12,3) | kg |
| unit_price | numeric(14,2) | |
| amount | numeric(14,2) | quantity × unit_price (stored) |

**purchase_orders**
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| code | text unique | e.g. PO-2026-0001 |
| request_id | int FK -> purchase_requests, unique | One PO per request |
| vendor_id | int FK -> vendors | |
| status | text | draft, pending_approval, approved, sent, rejected |
| total_amount | numeric(14,2) | |
| issued_at | timestamp | When generated |
| approved_at | timestamp | Null until approved |
| sent_at | timestamp | Null until emailed to vendor |
| pdf_path | text | Optional saved PDF |

**decisions** (one row per approval step per request)
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| request_id | int FK -> purchase_requests | |
| stage | text | a_lead, b_validation, b_lead |
| actor_id | int FK -> users | Who decided |
| action | text | approved, rejected |
| reason | text | Null unless rejected |
| decided_via | text | email, web |
| decided_at | timestamp | UTC |
| token_id | int FK -> action_tokens | Null for web |

**action_tokens** (the secret links in emails)
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| token_hash | text unique | Store a hash, not the raw token |
| request_id | int FK -> purchase_requests | |
| stage | text | a_lead, b_lead |
| approver_id | int FK -> users | |
| intended_action | text | approved or rejected |
| email_batch_id | int FK -> email_batches | Which email it came from |
| expires_at | timestamp | e.g. 7 days |
| used_at | timestamp | Null until used |
| created_at | timestamp | |

**email_batches** (one email to one approver with many items)
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| approver_id | int FK -> users | |
| stage | text | |
| subject | text | |
| item_count | int | |
| sent_at | timestamp | |
| status | text | queued, sent, failed |

**email_log**
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| to_email | text | |
| subject | text | |
| kind | text | approval_request, vendor_po, result_notice, reminder |
| status | text | queued, sent, failed |
| error | text | Null unless failed |
| related_request_id | int FK, nullable | |
| created_at / sent_at | timestamp | |

**audit_log**
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| user_id | int FK, nullable | Null for vendor/system actions |
| action | text | request_created, status_changed, token_used, email_sent, login, ... |
| entity_type / entity_id | text / int | e.g. purchase_request / 12 |
| detail | json | Before and after values, IP address |
| created_at | timestamp | UTC |

### 6.2 Relationships
```
departments 1---* users
departments 1---* purchase_requests
users       1---* purchase_requests        (requester)
vendors     1---* purchase_requests
purchase_requests 1---* request_items
purchase_requests 1---1 purchase_orders
purchase_requests 1---* decisions
users       1---* decisions                (actor)
purchase_requests 1---* action_tokens
users       1---* action_tokens            (approver)
email_batches 1---* action_tokens
email_batches 1---* email_log (optional group link)
```

---

## 7. Logic (rules the code must follow)

### 7.1 Creating a request
1. Requester fills the form. Items are added in a dynamic list (add/remove rows).
2. System checks: at least one item; quantity > 0; weight >= 0; unit price >= 0; needed_by is today or later.
3. System calculates `amount = quantity × unit_price` for each item and `total_amount = sum(amount)`.
4. Save as DRAFT, or submit at once (button "Submit for approval"). On submit, status becomes PENDING_A_LEAD.
5. System finds active Department A Leads. If none exist, block submit with a clear error.
6. System queues an approval email to the Department A Lead who is in the same department. (If there are more, pick the first active one, or send to all and let the first decision win.)

### 7.2 Sending approval emails (batching)
- Do not send one email per request at once. That fills the inbox.
- Put pending items for the same approver into one email, called a "batch".
- Options (choose with your manager):
  - **Daily digest** at a set time (e.g. 08:00 and 14:00 local time). Default.
  - **Instant** for high-value orders (e.g. total above a limit).
- Each batch lists every pending item with: request code, title/name, department, requester, needed_by date, weight, quantity, amount, total, and a short note.
- Each item has two buttons: **Approve** and **Reject**. Each button is a link with its own signed token.
- If a request was already decided before the batch is sent, leave it out at send time.

### 7.3 The signed link and confirmation page
1. Token payload: request id, stage, approver id, intended action, token id, expiry time.
2. Token is signed with the app secret key (itsdangerous). The database stores only a hash of the token.
3. Email link: `https://app.example.com/a/<token>`.
4. Opening the link (GET) shows the confirmation page:
   - Item details, current status, and the action ("You are about to APPROVE PR-2026-0001").
   - If the user wants to reject, there is also a "Reject instead" option with an optional reason box on the same page.
   - One big **Confirm** button.
   - Opening the link does not change anything.
5. Confirm sends a POST with the token.
6. The server checks, in order:
   - Token signature is valid.
   - Token row exists, is not used (`used_at` is null), and is not expired.
   - The approver is still active and still holds the stage role.
   - The request status matches the stage expected for this token (e.g. token for a_lead needs status PENDING_A_LEAD).
   - The request `version` matches the version saved in the token (see 7.5).
7. If all checks pass, in **one database transaction**:
   - Update request status and `version`.
   - Write a row in `decisions`.
   - Mark token `used_at = now`.
   - Write audit log rows.
   - Queue follow-up emails (next stage or requester notice).
8. The page shows a result: "PR-2026-0001 approved. The requester will be notified." or the reason it failed.
9. If the user taps twice or opens the link later: the page shows "Already decided" with the current status and who decided it and when. It never applies the action twice.

**Reject flow:** The reject link opens the same page, with a reason box (optional or required — ask your manager). On confirm, status becomes REJECTED and the requester gets an email with the reason.

### 7.4 After Department A approval
1. Status becomes PENDING_B_VALIDATION.
2. Department B Validator gets a web notification and/or an email (no action needed in the email, just a link to the validation page).
3. Validator opens the request, checks items, weights, prices, and vendor. Can edit values (each edit is logged), then clicks "Validate and generate PO".
4. System generates a PO code (PO-YYYY-NNNN), saves the `purchase_orders` row with status `pending_approval`, sets request status to PENDING_B_LEAD, and queues the approval email for the Department B Lead.
5. PO email to Department B Lead shows the PO details and the vendor, with Approve/Reject buttons.

### 7.5 Safe updates when two people act at the same time
Case: two Department A Leads get the same email and both tap Approve.
- Use the `version` column. Each status change increases `version` by 1.
- Use `UPDATE ... WHERE id = ? AND version = ?` (compare-and-set). Only one update succeeds.
- The second user sees: "This request was already approved by <name> at <time>."

### 7.6 Final approval and vendor email
1. Department B Lead approves. Status becomes APPROVED.
2. System queues a vendor email with PO code, items, amounts, totals, needed_by date, and contact details of the requester/department.
3. After the email is sent, PO status becomes `sent` and request status becomes SENT_TO_VENDOR.
4. If the vendor email fails, keep status APPROVED, log the error, retry with backoff (1 min, 5 min, 30 min), and show a warning to the admin.
5. The requester gets a notice: "Your request was approved and sent to the vendor."

### 7.7 Emails and retries
- Every email is first written to `email_log` with status `queued`.
- The scheduler sends queued emails, then sets status to `sent`.
- Failed sends are retried up to 3 times. After that, mark `failed` and show it in the admin page.
- Emails use HTML and a plain-text version. The plain-text version has the full links, so it works in any client.
- Email size stays small. If there are more than 20 items for one approver, split into several emails.

### 7.8 Reminders and expiry
- If a request is still pending after 24 hours, send one reminder email to the same approver (with the same links if still valid).
- Tokens expire after 7 days (configurable). An expired token shows: "This link has expired. Open the system to act." (or the system sends a fresh link on request.)

---

## 8. GUI design (screens)

### 8.1 Pages for staff (browser, works on phone)

**A. Login page** `/login`
- Email + password. Link: "Forgot password" (optional in v1).
- Error message on wrong login.

**B. Dashboard** `/dashboard` (changes by role)
- Requester: "My requests" table (code, title, amount, status badge, updated) + big button "New request".
- Dept A Lead: pending count + link to list; recent decisions.
- Dept B Validator: "Waiting for validation" table + button "Validate" on each row.
- Admin: counts of requests by status, failed emails, links to admin pages.

**C. New request** `/requests/new`
- Fields: title, department (fixed to user's department), vendor (optional), needed_by date, currency, note.
- Items table with rows: name, description, quantity, unit, weight, unit price, amount (auto). Buttons: "Add item", remove icon per row.
- Live total at the bottom.
- Buttons: "Save draft", "Submit for approval".

**D. Request list** `/requests`
- Filters: status, department, date from/to, search by code/title.
- Columns: code, title, requester, total, status (colored badge), needed_by, updated.
- Row click -> detail.

**E. Request detail** `/requests/<id>`
- Header: code, title, status badge, total.
- Items table.
- Vendor block (when set).
- Timeline: created, submitted, each decision (who, action, time, via email/web, reason), PO generated, PO sent.
- Action buttons for the current user's role (subject to status and role): Submit, Validate & Generate PO, Cancel.
- PO link when it exists.

**F. Validate request (Dept B)** `/requests/<id>/validate`
- Editable items and vendor fields.
- Price/weight check fields and a comment box.
- Button "Validate and generate PO" and "Send back" (optional: reject with reason; ask manager).

**G. Purchase order page** `/purchase-orders/<id>`
- Formal PO layout: company header, PO code, date, vendor name/email, items table, totals, needed_by, requested by.
- Buttons: "Print / Save as PDF" (browser print is enough for v1), "Resend to vendor" (admin only).

**H. Admin pages** `/admin/...` (admin only)
- Users: list, add, edit, activate/deactivate, reset password.
- Departments: list, add.
- Vendors: list, add, edit.
- Email log: list with status and errors, "Retry" button.
- Audit log: list with filters.
- Settings: digest times, token expiry days, reminder hours, high-value threshold.

**I. Public action pages (no login)**
- `/a/<token>` — confirmation page. Shows order details, action, Confirm button, "Reject instead" option with reason box. Clean, mobile-first layout.
- After confirm: result banner (success in green, "already decided" in amber, error in red).
- `/a/done` — simple "All done" page.

### 8.2 Email design (the main interface for managers)

**Approval email — subject:** `[Action needed] 3 purchase requests waiting for your approval`

**Body layout (HTML, single column, mobile-friendly):**
```
+--------------------------------------------------+
|  Inventory Approval System                       |
|  Hello <Name>, you have 3 requests to review.    |
|                                                  |
|  +--------------------------------------------+  |
|  | PR-2026-0012  Office chairs                |  |
|  | Dept: A  |  By: Ali  |  Needed: 30 Dec     |  |
|  | Qty 20 pcs | Weight 80 kg | $1,200.00      |  |
|  | [ Approve ]   [ Reject ]                   |  |
|  +--------------------------------------------+  |
|  | PR-2026-0013  Printer paper                |  |
|  | ...                                        |  |
|  | [ Approve ]   [ Reject ]                   |  |
|  +--------------------------------------------+  |
|                                                  |
|  Total: $2,450.00                                |
|  Links expire on 29 Dec 2026.                    |
|  You can approve some items and reject others.   |
+--------------------------------------------------+
```
- Buttons are links. "Approve" is green; "Reject" is red outline.
- Plain-text fallback lists items with full URLs.
- Footer: "You received this because you are the Department A Lead. Do not forward this email."

**Vendor email — subject:** `Purchase Order PO-2026-0007 from <Company>`
- Formal PO details, contact person, needed_by date.

**Result notice to requester — subject:** `Your request PR-2026-0012 was approved / rejected`

### 8.3 GUI look
- Colors: white background, dark gray text, one main color (blue), green for approve, red for reject, amber for pending.
- Mobile-first: tables scroll sideways or turn into cards under 600 px.
- Status badges with fixed colors for each status.
- Bootstrap 5 classes; no custom design system needed for v1.

---

## 9. Modules and folder structure

```
inventory-approval/
  app/
    __init__.py            # create_app(): Flask app, extensions, blueprints
    config.py              # config classes; reads .env
    extensions.py          # db, login_manager, csrf, scheduler instances
    models/
      __init__.py
      user.py              # User, Department
      vendor.py            # Vendor
      request.py           # PurchaseRequest, RequestItem
      purchase_order.py    # PurchaseOrder
      decision.py          # Decision
      token.py             # ActionToken
      email.py             # EmailBatch, EmailLog
      audit.py             # AuditLog
    routes/
      auth.py              # /login, /logout
      dashboard.py         # /dashboard
      requests.py          # create, list, detail, submit, cancel, validate
      actions.py           # /a/<token> confirm page + POST handler (public)
      purchase_orders.py   # /purchase-orders/<id>, print, resend
      admin.py             # users, departments, vendors, logs, settings
      api.py               # optional JSON endpoints
    services/
      request_service.py   # create, calculate totals, submit, cancel
      approval_service.py  # apply a decision safely (checks + transaction)
      po_service.py        # generate PO, build PO data
      token_service.py     # make token, verify token, mark used
      email_service.py     # build batch, render email, send via SMTP/API
      notify_service.py    # choose who gets which email/notice
      audit_service.py     # write audit rows
      pdf_service.py       # optional: HTML -> PDF for PO
    templates/
      base.html
      auth/login.html
      dashboard/index.html
      requests/list.html
      requests/new.html
      requests/detail.html
      requests/validate.html
      purchase_orders/show.html
      actions/confirm.html
      actions/result.html
      admin/users.html, departments.html, vendors.html, email_log.html, audit.html, settings.html
      emails/approval_request.html
      emails/approval_request.txt
      emails/vendor_po.html
      emails/result_notice.html
      emails/reminder.html
    static/
      css/app.css          # small overrides
      js/items.js          # add/remove item rows, live totals
      vendor/bootstrap.min.css
    jobs/
      scheduler.py         # APScheduler setup: send queue, digests, reminders
      tasks.py             # send_queued_emails, build_digests, send_reminders, expire_tokens
  migrations/              # Alembic files
  tests/
    conftest.py            # test app, test DB, fake email sender
    test_request_flow.py
    test_approval_actions.py
    test_tokens.py
    test_emails.py
  scripts/
    seed.py                # demo data: 2 departments, users, vendor, sample requests
  .env.example
  requirements.txt
  run.py                   # start web app
  run_scheduler.py         # start scheduler
  README.md
```

**Module responsibilities (one line each):**
- `models/*`: table definitions and small helper methods (e.g. `request.is_pending_for(stage)`).
- `routes/*`: read the request, call services, show a page. No business rules here.
- `request_service`: validate input, compute amounts, change draft/submit/cancel statuses.
- `approval_service`: the only place that applies approve/reject. Handles all checks, the transaction, and follow-up queueing.
- `token_service`: create signed tokens, verify, expire, mark used.
- `email_service`: render templates, send by SMTP or API, write `email_log`, retry logic.
- `notify_service`: decide who must be told about each event.
- `jobs/tasks.py`: scheduled functions.
- `seed.py`: fills a demo database so you can test without typing data.

---

## 10. Security and safety

| Risk | Control |
|---|---|
| Someone guesses an approval link | Tokens are signed and contain a random id; links are long and impossible to guess |
| Link opens by an email scanner and approves by accident | GET never changes data; a Confirm button (POST) is required |
| Link forwarded to the wrong person | Token is tied to the approver id; check approver is active and has the role; message shows the approver name |
| Link used after its purpose is gone | Status check + version check + `used_at` + expiry |
| Double click | Single-use token, transaction, version check |
| Fake form posts on staff pages | CSRF protection with Flask-WTF |
| Password theft | Hashed passwords (never plain), HTTPS only, session cookie flags |
| Token leak from the database | Store only a hash of the token |
| Wrong amounts | Server recalculates amounts; never trust values from the browser |
| Email spoofing of vendor mail | Vendor email only goes out from the server after an approved PO |
| No record of who did what | Audit log for every status change and token use |

**Note:** Email is not fully secure. A forwarded link can be used by whoever has it. This is a known trade-off of email approval. Keep tokens short-lived and tied to the approver. Ask your manager if high-value orders need extra check (e.g. a confirmation code or web login).

---

## 11. Configuration (`.env` keys)

```
FLASK_ENV=development
SECRET_KEY=change-me
DATABASE_URL=sqlite:///instance/app.db
PUBLIC_BASE_URL=https://app.example.com

MAIL_MODE=smtp                 # smtp | sendgrid | mailgun
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
MAIL_FROM=approvals@example.com
MAIL_FROM_NAME=Inventory Approval System

TOKEN_EXPIRY_DAYS=7
DIGEST_TIMES=08:00,14:00       # local time
REMINDER_HOURS=24
HIGH_VALUE_LIMIT=5000
MAX_ITEMS_PER_EMAIL=20
TIMEZONE=Asia/Karachi
```

---

## 12. Build order (milestones)

| # | Milestone | Done when |
|---|---|---|
| 1 | Project skeleton + config + database models + migrations | Tables created; `seed.py` fills demo data |
| 2 | Login + roles + dashboard shell | Users can log in and see the right dashboard |
| 3 | Create/edit/submit request + amount calculation | Requester creates a request; status = PENDING_A_LEAD |
| 4 | Token service + confirmation page + approval service | With a printed test link, Approve/Reject works and updates status safely |
| 5 | Email service + approval email template + queue | Real email arrives; buttons open the confirmation page |
| 6 | Department B validation + PO generation | Validator generates a PO; status = PENDING_B_LEAD |
| 7 | PO approval email + vendor email + result notices | Full flow works end to end |
| 8 | Scheduler: digests, retries, reminders, expiry | Emails send on time and retry on failure |
| 9 | Admin pages + audit log + email log | Admin manages users/vendors and sees failures |
| 10 | Tests + README + demo script | `pytest` passes; you can demo the whole flow to your manager |

---

## 13. Open questions for your manager

1. Which email service or company mail account can the system send from?
2. Should approval be a digest at fixed times, or instant for each request?
3. Is a rejection reason required?
4. Who exactly is Department B Validator and Department B Lead in the system?
5. What are the exact fields on the purchase order the company needs? (Your notes list weight, price, amount, date, name.)
6. Does the vendor get a PDF attachment or the PO in the email body?
7. Is there an existing database or system that this must connect to?
8. What is the "high value" limit that should skip batching and go at once?
9. Is email approval acceptable for every amount, or do large orders need extra checks?
10. Which language should the email and pages use?
