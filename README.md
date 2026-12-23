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
flask --app run.py db upgrade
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

## Demo accounts (fictional data)

| Name | Email | Password | Role / scope |
|---|---|---|---|
| Demo Employee | demo.employee@example.test | DemoPass123! | EMPLOYEE |
| Demo Management Lead | demo.mgmt@example.test | DemoPass123! | LEAD / FIRST_APPROVAL |
| Demo Packaging Lead | demo.packaging@example.test | DemoPass123! | LEAD / PACKAGING_APPROVAL |
| Demo Administrator | demo.admin@example.test | DemoPass123! | ADMIN |

## Current status

Implemented:
- Application factory, configuration, SQLAlchemy models and migrations
- Login/logout with session handling and audit entries
- Scoped role/assignment authorization helpers
- Repeatable demo seed script
- Draft order creation and editing with catalogue products and server-side totals
- Draft submission: creates the first approval stage and approver assignment

Not yet implemented:
- Portal approval queue and decision route
- Email approval tokens, confirmation page and email templates
- Transactional outbox worker and email provider adapter
- Packaging-stage handling after first approval
- Fulfilment tracking, admin screens and automated tests
