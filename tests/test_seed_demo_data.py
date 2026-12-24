from decimal import Decimal

from app.extensions import db
from app.models import (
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
from app.services.authentication_service import verify_password
from app.services.authorization_service import AuthorizationService
from scripts.seed_demo_data import DEMO_PASSWORD, seed as run_seed

DEMO_EMAILS = (
    "demo.employee@example.test",
    "demo.mgmt@example.test",
    "demo.packaging@example.test",
    "demo.admin@example.test",
)


def test_initial_seed_creates_demo_catalogue_and_accounts(app):
    with app.app_context():
        run_seed()

        departments = {d.code: d for d in Department.query.all()}
        assert set(departments) == {"MANAGEMENT", "PACKAGING", "OPERATIONS"}
        assert all(d.is_active for d in departments.values())

        roles = {r.name for r in Role.query.all()}
        assert roles == {"EMPLOYEE", "LEAD", "ADMIN"}

        users = {u.email: u for u in User.query.all()}
        assert set(users) == set(DEMO_EMAILS)
        assert users["demo.employee@example.test"].full_name == "Demo Employee"
        assert users["demo.mgmt@example.test"].full_name == "Demo Management Lead"
        assert users["demo.packaging@example.test"].full_name == "Demo Packaging Lead"
        assert users["demo.admin@example.test"].full_name == "Demo Administrator"
        for user in users.values():
            assert user.is_active is True
            assert user.password_hash != DEMO_PASSWORD
            assert verify_password(user.password_hash, DEMO_PASSWORD)

        assignments = UserRoleAssignment.query.all()
        assert len(assignments) == 4
        by_email = {}
        for assignment in assignments:
            user = db.session.get(User, assignment.user_id)
            role = db.session.get(Role, assignment.role_id)
            department = (
                db.session.get(Department, assignment.department_id)
                if assignment.department_id
                else None
            )
            by_email[user.email] = (
                role.name,
                department.code if department else None,
                assignment.approval_scope,
                assignment.is_active,
            )

        assert by_email["demo.employee@example.test"] == ("EMPLOYEE", "OPERATIONS", None, True)
        assert by_email["demo.mgmt@example.test"] == (
            "LEAD",
            "MANAGEMENT",
            "FIRST_APPROVAL",
            True,
        )
        assert by_email["demo.packaging@example.test"] == (
            "LEAD",
            "PACKAGING",
            "PACKAGING_APPROVAL",
            True,
        )
        assert by_email["demo.admin@example.test"] == ("ADMIN", None, None, True)

        customers = {c.customer_code: c for c in Customer.query.all()}
        assert set(customers) == {"CUST-DEMO-01", "CUST-DEMO-02"}
        assert all(c.is_active for c in customers.values())
        assert all(
            (c.contact_email or "").endswith(".test") for c in customers.values()
        )

        products = {p.product_code: p for p in Product.query.all()}
        assert set(products) == {"PRD-A", "PRD-B", "PRD-C"}
        assert all(p.is_active for p in products.values())
        assert products["PRD-A"].unit_of_measure == "kg"
        assert products["PRD-A"].default_unit_price == Decimal("120.00")
        assert products["PRD-B"].unit_of_measure == "drum"
        assert products["PRD-B"].default_unit_price == Decimal("450.00")
        assert products["PRD-C"].unit_of_measure == "units"
        assert products["PRD-C"].default_unit_price == Decimal("25.00")

        order = Order.query.filter_by(order_number="ORD-DEMO-0001").one()
        assert order.status == "PENDING_FIRST_APPROVAL"
        assert order.customer.customer_code == "CUST-DEMO-01"
        assert order.created_by.email == "demo.employee@example.test"
        assert order.total_amount == Decimal("49000.00")
        assert len(order.items) == 3
        assert len(order.stages) == 1
        stage = order.stages[0]
        assert stage.stage_code == "FIRST_APPROVAL"
        assert stage.status == "PENDING"
        assert stage.department.code == "MANAGEMENT"
        assert len(stage.assignments) == 1
        assert stage.assignments[0].approver.email == "demo.mgmt@example.test"

        assert AuditLog.query.filter_by(action="SEED_DEMO_DATA").count() == 1


def test_repeated_seed_is_idempotent(app):
    with app.app_context():
        run_seed()
        counts_before = {
            "departments": Department.query.count(),
            "roles": Role.query.count(),
            "users": User.query.count(),
            "assignments": UserRoleAssignment.query.count(),
            "customers": Customer.query.count(),
            "products": Product.query.count(),
            "orders": Order.query.count(),
            "order_items": OrderItem.query.count(),
            "stages": ApprovalStage.query.count(),
            "approval_assignments": ApprovalAssignment.query.count(),
            "audit_logs": AuditLog.query.count(),
        }
        ids_before = {
            "users": sorted(u.id for u in User.query.all()),
            "customers": sorted(c.id for c in Customer.query.all()),
            "products": sorted(p.id for p in Product.query.all()),
            "assignments": sorted(a.id for a in UserRoleAssignment.query.all()),
        }

        run_seed()
        run_seed()

        counts_after = {
            "departments": Department.query.count(),
            "roles": Role.query.count(),
            "users": User.query.count(),
            "assignments": UserRoleAssignment.query.count(),
            "customers": Customer.query.count(),
            "products": Product.query.count(),
            "orders": Order.query.count(),
            "order_items": OrderItem.query.count(),
            "stages": ApprovalStage.query.count(),
            "approval_assignments": ApprovalAssignment.query.count(),
            "audit_logs": AuditLog.query.count(),
        }
        ids_after = {
            "users": sorted(u.id for u in User.query.all()),
            "customers": sorted(c.id for c in Customer.query.all()),
            "products": sorted(p.id for p in Product.query.all()),
            "assignments": sorted(a.id for a in UserRoleAssignment.query.all()),
        }

        assert counts_after == counts_before
        assert ids_after == ids_before
        assert AuditLog.query.filter_by(action="SEED_DEMO_DATA").count() == 1

        order = Order.query.filter_by(order_number="ORD-DEMO-0001").one()
        assert len(order.items) == 3
        assert len(order.stages) == 1

        for email in DEMO_EMAILS:
            user = User.query.filter_by(email=email).one()
            assert verify_password(user.password_hash, DEMO_PASSWORD)


def test_seed_handles_existing_populated_database_without_overwriting(app):
    with app.app_context():
        custom_department = Department(code="QUALITY", name="Quality", is_active=True)
        custom_user = User(
            full_name="Existing Person",
            email="existing@example.test",
            password_hash="existing-hash-placeholder",
            is_active=True,
        )
        custom_customer = Customer(
            customer_code="CUST-EXISTING",
            name="Existing Customer",
            is_active=True,
        )
        db.session.add_all([custom_department, custom_user, custom_customer])
        db.session.flush()

        run_seed()

        # Existing records are preserved.
        assert db.session.get(User, custom_user.id) is not None
        assert db.session.get(Customer, custom_customer.id) is not None
        assert db.session.get(Department, custom_department.id) is not None
        assert User.query.filter_by(email="existing@example.test").count() == 1

        # Admin changes to demo records are not overwritten by a reseed.
        mgmt = User.query.filter_by(email="demo.mgmt@example.test").one()
        mgmt.full_name = "Renamed Management Lead"
        lead_assignment = UserRoleAssignment.query.filter_by(
            user_id=mgmt.id, approval_scope="FIRST_APPROVAL"
        ).one()
        lead_assignment.is_active = False
        db.session.commit()

        run_seed()

        db.session.expire_all()
        mgmt = User.query.filter_by(email="demo.mgmt@example.test").one()
        assert mgmt.full_name == "Renamed Management Lead"
        assert (
            UserRoleAssignment.query.filter_by(
                user_id=mgmt.id, approval_scope="FIRST_APPROVAL"
            ).one().is_active
            is False
        )
        assert User.query.filter_by(email="demo.mgmt@example.test").count() == 1
        assert Department.query.filter_by(code="QUALITY").count() == 1
        assert Customer.query.filter_by(customer_code="CUST-EXISTING").count() == 1
        assert Order.query.filter_by(order_number="ORD-DEMO-0001").count() == 1


def test_seed_relationships_and_authorization_are_consistent(app):
    with app.app_context():
        run_seed()

        employee = User.query.filter_by(email="demo.employee@example.test").one()
        mgmt = User.query.filter_by(email="demo.mgmt@example.test").one()
        packaging = User.query.filter_by(email="demo.packaging@example.test").one()
        admin = User.query.filter_by(email="demo.admin@example.test").one()

        assert AuthorizationService.can_create_order(employee.id)
        assert not AuthorizationService.can_create_order(mgmt.id)
        assert not AuthorizationService.can_create_order(packaging.id)
        assert not AuthorizationService.can_create_order(admin.id)
        assert AuthorizationService.can_access_admin(admin.id)
        assert not AuthorizationService.can_access_admin(mgmt.id)

        management = Department.query.filter_by(code="MANAGEMENT").one()
        packaging_dept = Department.query.filter_by(code="PACKAGING").one()
        assert AuthorizationService.can_approve_stage(
            mgmt.id,
            department_id=management.id,
            stage_code="FIRST_APPROVAL",
        )
        assert not AuthorizationService.can_approve_stage(
            mgmt.id,
            department_id=packaging_dept.id,
            stage_code="PACKAGING_APPROVAL",
        )
        assert AuthorizationService.can_approve_stage(
            packaging.id,
            department_id=packaging_dept.id,
            stage_code="PACKAGING_APPROVAL",
        )
        assert not AuthorizationService.can_approve_stage(
            packaging.id,
            department_id=management.id,
            stage_code="FIRST_APPROVAL",
        )
        assert not AuthorizationService.can_approve_stage(
            admin.id,
            department_id=management.id,
            stage_code="FIRST_APPROVAL",
        )

        order = Order.query.filter_by(order_number="ORD-DEMO-0001").one()
        assert order.customer is not None
        assert order.created_by is not None
        assert len(order.items) == 3
        for item in order.items:
            assert db.session.get(Product, item.product_id) is not None
            assert item.product_code_snapshot.startswith("PRD-")
            assert item.quantity > 0
            assert item.line_total == item.quantity * item.unit_price_snapshot
        assert order.total_amount == sum(item.line_total for item in order.items)

        stage = order.stages[0]
        assert stage.department_id == management.id
        assignment = stage.assignments[0]
        assert assignment.approver_user_id == mgmt.id
        assert AuthorizationService.can_decide_stage(mgmt.id, stage.id)
        assert not AuthorizationService.can_decide_stage(packaging.id, stage.id)
        assert not AuthorizationService.can_decide_stage(admin.id, stage.id)
