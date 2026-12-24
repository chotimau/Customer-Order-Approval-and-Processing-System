# Customer-Order-Approval-and-Processing-System

To allow designated department leads to review and approve or reject customer orders from a mobile-friendly email workflow, while maintaining a reliable internal application and complete decision history.

The design specification is in `customer_order_approval_system_design.md`.

## Prerequisites

- Python 3.12 or newer
- pip
- SQLite for local development

## Setup (local development)

```bash
python -m venv .venv
.venv/Scripts/activate        # Windows (Git Bash); use source .venv/bin/activate on Linux/macOS
pip install -r requirements.txt
cp .env.example .env          # then set SECRET_KEY and other values as needed
python -m flask --app run.py db upgrade
python scripts/seed_demo_data.py
```

## Run

```bash
python run.py
```

Open `http://127.0.0.1:5000`.

The outbox worker scaffold is started with:

```bash
python run_worker.py
```

## Tests

Automated tests use pytest with a temporary SQLite database created by the
Alembic migrations:

```bash
python -m pytest -q
```

## Demo data and catalogue (seed script)

Run the seed script after the database migration:

```bash
python scripts/seed_demo_data.py
```

The script uses the configured database (`DATABASE_URL`). It creates or keeps
fictional demo departments, roles, users, customers and products:

- Departments: `MANAGEMENT`, `PACKAGING`, `OPERATIONS` (example names from the
design document, not confirmed company names).
- Roles: `EMPLOYEE`, `LEAD`, `ADMIN`.
- Customers: `CUST-DEMO-01` (Example Wholesale Company) and `CUST-DEMO-02`
(Sample Textile Mills).
- Products: `PRD-A` (kg), `PRD-B` (drum) and `PRD-C` (units), with fictional
prices in USD.
- The example fictional order `ORD-DEMO-0001` from design section 19.2, with
three items, a pending `FIRST_APPROVAL` stage and one assignment to the Demo
Management Lead.

All demo email addresses use the `.test` domain. No real employee or customer
data is used.

The seed is repeatable and additive:

- Running the script again does not create duplicate departments, roles,
  users, role assignments, customers, products, order items or approval
  records.
- Existing records are not deleted, reset or overwritten. Changes made through
default admin screens, such as renamed users or deactivated assignments, stay
  unchanged.
- A missing password hash for a demo user is filled with a new hash. An
existing hash is left unchanged.
- Demo passwords are stored only as Werkzeug password hashes.
- The local SQLite database file is not deleted or recreated.

## Demo accounts (fictional data)

| Name | Email | Password | Role / scope | Department |
|---|---|---|---|---|
| Demo Employee | demo.employee@example.test | DemoPass123! | EMPLOYEE | OPERATIONS |
| Demo Management Lead | demo.mgmt@example.test | DemoPass123! | LEAD / FIRST_APPROVAL | MANAGEMENT |
| Demo Packaging Lead | demo.packaging@example.test | DemoPass123! | LEAD / PACKAGING_APPROVAL | PACKAGING |
| Demo Administrator | demo.admin@example.test | DemoPass123! | ADMIN | — |

## Authentication and authorization

- Login and logout are handled by the portal. Passwords are stored only as
  Werkzeug password hashes.
- All protected routes require a signed-in, active user. An inactive user cannot
  log in, and an existing session stops working when the account is disabled.
- Roles are stored in `roles` and assigned with `user_role_assignments`. Role
  checks are enforced on the server for every protected route.
- `EMPLOYEE` users can view and edit their own orders, create drafts and submit
  their own drafts. They cannot approve orders or use admin screens.
- `LEAD` users need an active department and approval scope
  (`FIRST_APPROVAL` or `PACKAGING_APPROVAL`). Approval authority checks require
  all of: active user, active `LEAD` assignment with the exact department and
  scope, active assignment to the specific pending stage, matching order
  status and matching order version. A lead can view orders they created or
  orders where they have a currently valid pending-stage assignment for their
  active department and scope. A stale approval assignment does not grant
  access after the role, department or assignment is revoked.
- `ADMIN` users can access admin screens, view all orders, manage users, role
  assignments, departments, products and customers, and view read-only audit
  logs, email outbox logs and a safe configuration summary. Admin access does
  not grant approval authority. Admin accounts do not create orders unless an
  `EMPLOYEE` role is also assigned.
- `roles_required` redirects unauthenticated users to login and returns HTTP 403
  for signed-in users without the required role.
- Login only redirects to local paths. External URLs, protocol-relative
  targets (`//host`), triple-slash targets (`///host`), backslash targets and
  control characters are rejected and fall back to the dashboard.
- In non-development, non-testing environments (`APP_ENV`), session cookies are
  marked `Secure`.

## Admin screens

`/admin` is available to users with the `ADMIN` role:

- Users: create and edit accounts, enable/disable accounts, add and deactivate
  role assignments. A `LEAD` assignment requires an active department and an
  approval scope.
- Departments, demo products and demo customers: create and edit records.
- Audit log and email outbox log: read-only views.
- Configuration: read-only safe summary. Settings are managed through
  environment variables (`.env` for local development); the admin page cannot
  edit them. `SECRET_KEY`, `SMTP_PASSWORD` and the full database URL are never
  shown. Changing configuration requires editing the environment and
  restarting the application. Editable runtime configuration is outside the
  current admin interface.

Admin changes write audit log entries.

## Order entry

Employees with the `EMPLOYEE` role use `/orders/new` to enter an order that a
customer sent through existing channels. The customer does not use the
application directly.

- Select an active customer.
- Add one or more product rows with quantities. The unit comes from the
  selected product.
- Enter an optional customer reference, notes, requested delivery date and
  currency.
- Save the draft, then edit it at `/orders/<id>/edit` or submit it from the
  order detail page.

Server-side rules:

- Only the `EMPLOYEE` role can create, edit or submit orders. A `LEAD` or
  `ADMIN` account needs an additional `EMPLOYEE` role assignment.
- An employee can edit and submit only their own drafts. Submitted orders are
  read-only in this phase.
- The customer must exist and be active. Every product must exist and be
  active.
- An order needs at least one line item.
- Quantities must be numeric, greater than zero and have at most three decimal
  places. The maximum is 999999999.999.
- Customer reference is limited to 100 characters and notes to 2000
  characters.
- The requested delivery date must use the `YYYY-MM-DD` format. The business
  rule for requested dates is not confirmed, so no past-date or lead-time rule
  is applied.
- Unexpected form fields and invalid IDs are rejected. Product names, prices
  and totals from the browser are not accepted.
- Totals are calculated on the server from the catalogue unit price. If any
  selected product has no price, the order total stays empty.
- Submission sets the order to `PENDING_FIRST_APPROVAL`, increments the order
  version, creates one `FIRST_APPROVAL` stage and assigns exactly one
  designated active `FIRST_APPROVAL` lead. The first approver is not
  hard-coded to Management: the route comes from the active `LEAD` role
  assignment with department and `FIRST_APPROVAL` scope. If no active
  first-approval lead exists, or more than one active lead is configured,
  submission fails with a message and the order stays a draft.
- Order creation, editing and submission write audit entries
  (`ORDER_DRAFT_CREATED`, `ORDER_DRAFT_UPDATED`, `ORDER_SUBMITTED`).

Portal approval decisions use the Phase 5 workflow service through
`/approvals` and `/orders/<id>/approvals/<stage_id>/decide`. Email approval
tokens, outbox processing and fulfilment updates are still not included.

## Workflow engine

`app/services/workflow_service.py` is the single server-side workflow engine.
Portal and email approval channels will call the same decision method later.

- Order status transitions are explicit:
  - `DRAFT -> PENDING_FIRST_APPROVAL` or `CANCELLED`
  - `PENDING_FIRST_APPROVAL -> PENDING_PACKAGING_APPROVAL`, `REJECTED` or
    `CANCELLED`
  - `PENDING_PACKAGING_APPROVAL -> READY_FOR_FULFILMENT`, `REJECTED` or
    `CANCELLED`
  - `READY_FOR_FULFILMENT -> PACKING` or `SHIPPED`
  - `PACKING -> PACKED`
  - `PACKED -> SHIPPED`
  - `SHIPPED`, `REJECTED` and `CANCELLED` are terminal.
- Invalid transitions are rejected with a clear error and no database change.
- A stage decision is possible only when all of these are true: the actor is
  an active user, the actor has an active `LEAD` assignment for the stage's
  exact department and approval scope, the actor has an ACTIVE assignment on
  that exact stage, the stage is `PENDING` with no existing decision, the
  order is in the matching pending status and the order version matches the
  stage version.
- An unassigned lead, a lead assigned only to another stage, an admin and an
  employee cannot decide a stage. Admin access is not approval authority.
- Approving `FIRST_APPROVAL` records the stage decision and moves the order to
  `PENDING_PACKAGING_APPROVAL`. Approving `PACKAGING_APPROVAL` moves the order
  to `READY_FOR_FULFILMENT`. Rejecting either stage moves the stage and order
  to `REJECTED` and stops forward progress.
- A stage cannot be decided twice. A rejected or cancelled order cannot
  advance. A Packaging stage cannot be decided while the order is still
  pending first approval.
- Stage decisions are stored separately from the overall order status in
  `approval_decisions`, with actor, action, channel, timestamp, order version
  and structured rejection reason. The stage stores its status and decision
  timestamp.
- Rejection reason categories are configuration values in `app/config.py`
  (`REJECTION_REASON_OPTIONS` and `REJECTION_REASON_OTHER_CODE`). The temporary
  demo options are `INCORRECT_INFORMATION`, `MISSING_INFORMATION`,
  `REQUIRES_CLARIFICATION` and `OTHER`. They are provisional and not confirmed
  company categories. A rejection without a selected configured category is
  rejected. `OTHER` requires a non-empty explanation. The category and the
  optional/additional explanation are stored in separate fields
  (`reason_category` and `reason_explanation`). No default reason is assumed.
- Decisions write audit entries `APPROVAL_STAGE_APPROVED` or
  `APPROVAL_STAGE_REJECTED` and `ORDER_STATUS_CHANGED`. Audit entries include
  the order, stage, actor, action, channel, timestamp and decision information,
  and never include approval tokens or secrets.
- Automatic creation and notification of the next Packaging stage is left for
  Phase 8. Phase 5 moves the order to `PENDING_PACKAGING_APPROVAL` after first
  approval. No cancellation action or post-submission amendment workflow is
  implemented because those policies are not confirmed.

## Current status

Implemented:
- Portal approval queue and decision route for authorized leads
- Application factory, configuration, SQLAlchemy models and migrations
- Login/logout with session handling, audit entries, inactive-user blocking and
  safe redirect handling
- Scoped role/assignment authorization helpers, including stage-level approval
  authority checks
- Admin screens for users, role assignments, departments, products, customers,
  read-only audit/email logs and safe configuration
- Repeatable demo seed script for fictional departments, users, role
  assignments, customers, products and the example order
- Order entry: draft creation, editing, item changes, validation,
  server-side totals and submission with the first approval stage
- Workflow engine: explicit order transitions, single designated stage
  approver checks, stage approve/reject decisions, structured configurable
  rejection reasons with audit history
- Automated pytest tests for authentication, roles, scopes, admin authority,
  demo seeding, order entry and workflow transitions

Not yet implemented:
- Email approval tokens, confirmation page and email templates
- Transactional outbox worker and email provider adapter
- Packaging-stage handling after first approval
- Fulfilment tracking
- Order cancellation and post-submission amendment workflow (policy TBD)
- Automated tests for later workflow phases
