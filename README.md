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

## Current status

Implemented:
- Application factory, configuration, SQLAlchemy models and migrations
- Login/logout with session handling, audit entries, inactive-user blocking and
  safe redirect handling
- Scoped role/assignment authorization helpers, including stage-level approval
  authority checks
- Admin screens for users, role assignments, departments, products, customers,
  read-only audit/email logs and safe configuration
- Repeatable demo seed script for fictional departments, users, role
  assignments, customers, products and the example order
- Draft order creation and editing with catalogue products and server-side totals
- Draft submission: creates the first approval stage and approver assignment
- Automated pytest tests for authentication, roles, scopes and admin authority

Not yet implemented:
- Portal approval queue and decision route
- Email approval tokens, confirmation page and email templates
- Transactional outbox worker and email provider adapter
- Packaging-stage handling after first approval
- Fulfilment tracking
- Automated tests for later workflow phases
