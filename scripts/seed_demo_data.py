import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    ApprovalAssignment,
    ApprovalStage,
    AuditLog,
    Customer,
    Department,
    Order,
    OrderItem,
    Product,
    Role,
    User,
    UserRoleAssignment,
)
from app.services.authentication_service import set_password_hash  # noqa: E402

DEMO_PASSWORD = "DemoPass123!"


def _get_or_create(model, filters, defaults=None):
    instance = model.query.filter_by(**filters).first()
    if instance:
        return instance, False
    instance = model(**filters, **(defaults or {}))
    db.session.add(instance)
    db.session.flush()
    return instance, True


def seed() -> None:
    """Create or keep the fictional demo data.

    The seed is additive and repeatable. Existing records are not deleted,
    overwritten or duplicated, so it is safe to run on a populated database.
    """
    departments = {}
    for code, name in (
        ("MANAGEMENT", "Management"),
        ("PACKAGING", "Packaging"),
        ("OPERATIONS", "Operations"),
    ):
        department, _ = _get_or_create(
            Department,
            {"code": code},
            {"name": name, "is_active": True},
        )
        departments[code] = department

    roles = {}
    for role_name in ("EMPLOYEE", "LEAD", "ADMIN"):
        role, _ = _get_or_create(Role, {"name": role_name})
        roles[role_name] = role

    users = {}
    for full_name, email in (
        ("Demo Employee", "demo.employee@example.test"),
        ("Demo Management Lead", "demo.mgmt@example.test"),
        ("Demo Packaging Lead", "demo.packaging@example.test"),
        ("Demo Administrator", "demo.admin@example.test"),
    ):
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(
                full_name=full_name,
                email=email,
                password_hash=set_password_hash(DEMO_PASSWORD),
                is_active=True,
            )
            db.session.add(user)
            db.session.flush()
        elif not user.password_hash:
            # Never store or reset to a plaintext password. Fill a missing
            # hash only; an existing password is left unchanged.
            user.password_hash = set_password_hash(DEMO_PASSWORD)
        users[email] = user

    assignment_specs = (
        ("demo.employee@example.test", "EMPLOYEE", "OPERATIONS", None),
        ("demo.mgmt@example.test", "LEAD", "MANAGEMENT", "FIRST_APPROVAL"),
        ("demo.packaging@example.test", "LEAD", "PACKAGING", "PACKAGING_APPROVAL"),
        ("demo.admin@example.test", "ADMIN", None, None),
    )
    for email, role_name, department_code, scope in assignment_specs:
        _get_or_create(
            UserRoleAssignment,
            {
                "user_id": users[email].id,
                "role_id": roles[role_name].id,
                "department_id": departments[department_code].id if department_code else None,
                "approval_scope": scope,
            },
            {"is_active": True},
        )

    customers = {}
    for code, name, contact_email, phone, address in (
        (
            "CUST-DEMO-01",
            "Example Wholesale Company",
            "orders@wholesale.example.test",
            "+92-300-0000001",
            "Demo Industrial Area",
        ),
        (
            "CUST-DEMO-02",
            "Sample Textile Mills",
            "procurement@textile.example.test",
            "+92-300-0000002",
            "Demo Plot 14",
        ),
    ):
        customer, _ = _get_or_create(
            Customer,
            {"customer_code": code},
            {
                "name": name,
                "contact_email": contact_email,
                "contact_phone": phone,
                "address": address,
                "is_active": True,
            },
        )
        customers[code] = customer

    products = {}
    for code, name, description, unit, price in (
        ("PRD-A", "Product A", "Placeholder demo item A", "kg", Decimal("120.00")),
        ("PRD-B", "Product B", "Placeholder demo item B", "drum", Decimal("450.00")),
        ("PRD-C", "Product C", "Placeholder demo item C", "units", Decimal("25.00")),
    ):
        product, _ = _get_or_create(
            Product,
            {"product_code": code},
            {
                "name": name,
                "description": description,
                "unit_of_measure": unit,
                "default_unit_price": price,
                "currency": "USD",
                "is_active": True,
            },
        )
        products[code] = product

    # Example fictional order from design section 19.2.
    order, _ = _get_or_create(
        Order,
        {"order_number": "ORD-DEMO-0001"},
        {
            "customer_id": customers["CUST-DEMO-01"].id,
            "created_by_user_id": users["demo.employee@example.test"].id,
            "status": "PENDING_FIRST_APPROVAL",
            "customer_reference": "REF-DEMO-101",
            "requested_delivery_date": "2026-12-31",
            "notes": "Seeded dummy order for local development",
            "currency": "USD",
            "subtotal": Decimal("49000.00"),
            "total_amount": Decimal("49000.00"),
            "version": 2,
            "submitted_at": "2026-12-22T09:00:00+00:00",
        },
    )

    if not order.items:
        for code, quantity, unit_price, line_total in (
            ("PRD-A", Decimal("200"), Decimal("120.00"), Decimal("24000.00")),
            ("PRD-B", Decimal("50"), Decimal("450.00"), Decimal("22500.00")),
            ("PRD-C", Decimal("100"), Decimal("25.00"), Decimal("2500.00")),
        ):
            product = products[code]
            order.items.append(
                OrderItem(
                    product_id=product.id,
                    product_code_snapshot=product.product_code,
                    product_name_snapshot=product.name,
                    description_snapshot=product.description,
                    quantity=quantity,
                    unit_of_measure_snapshot=product.unit_of_measure,
                    unit_price_snapshot=unit_price,
                    line_total=line_total,
                )
            )

    if order.status == "PENDING_FIRST_APPROVAL" and not order.stages:
        stage = ApprovalStage(
            order_id=order.id,
            stage_code="FIRST_APPROVAL",
            department_id=departments["MANAGEMENT"].id,
            status="PENDING",
            sequence_number=1,
            order_version=order.version,
        )
        db.session.add(stage)
        db.session.flush()
        db.session.add(
            ApprovalAssignment(
                approval_stage_id=stage.id,
                approver_user_id=users["demo.mgmt@example.test"].id,
                assignment_status="ACTIVE",
            )
        )

    if not AuditLog.query.filter_by(action="SEED_DEMO_DATA").first():
        db.session.add(
            AuditLog(
                actor_user_id=users["demo.employee@example.test"].id,
                action="SEED_DEMO_DATA",
                entity_type="database",
                entity_id="demo-seed",
                after_json=json.dumps(
                    {
                        "order_number": "ORD-DEMO-0001",
                        "status": order.status,
                    }
                ),
                channel="CLI",
            )
        )

    db.session.commit()
    print("Seeded demo data successfully.")


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        seed()
