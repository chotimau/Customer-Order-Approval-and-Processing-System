import sys
from pathlib import Path

import pytest
from flask_migrate import upgrade

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    ApprovalAssignment,
    ApprovalStage,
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

TEST_PASSWORD = "CorrectHorse1!"


@pytest.fixture(autouse=True)
def _push_request_context():
    """Override pytest-flask so each request gets a fresh context."""
    yield


@pytest.fixture
def app(tmp_path):
    db_path = tmp_path / "test.db"

    class TestConfig(Config):
        TESTING = True
        WTF_CSRF_ENABLED = False
        APP_ENV = "testing"
        SECRET_KEY = "test-secret-value-do-not-show"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path.as_posix()}"
        SESSION_COOKIE_SECURE = False
        PUBLIC_BASE_URL = "http://localhost"

    application = create_app(TestConfig)
    with application.app_context():
        upgrade(directory=str(ROOT / "migrations"))
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seed(app):
    with app.app_context():
        departments = {}
        for code, name in (
            ("MANAGEMENT", "Management"),
            ("PACKAGING", "Packaging"),
            ("OPERATIONS", "Operations"),
        ):
            department = Department(code=code, name=name, is_active=True)
            db.session.add(department)
            departments[code] = department
        db.session.flush()

        roles = {}
        for name in ("EMPLOYEE", "LEAD", "ADMIN"):
            role = Role(name=name)
            db.session.add(role)
            roles[name] = role
        db.session.flush()

        password_hash = set_password_hash(TEST_PASSWORD)

        def make_user(full_name, email, is_active=True):
            user = User(
                full_name=full_name,
                email=email,
                password_hash=password_hash,
                is_active=is_active,
            )
            db.session.add(user)
            db.session.flush()
            return user

        def assign(user, role_name, department_code=None, scope=None, is_active=True):
            assignment = UserRoleAssignment(
                user_id=user.id,
                role_id=roles[role_name].id,
                department_id=departments[department_code].id if department_code else None,
                approval_scope=scope,
                is_active=is_active,
            )
            db.session.add(assignment)
            db.session.flush()
            return assignment

        employee = make_user("Employee One", "employee@test.local")
        employee2 = make_user("Employee Two", "employee2@test.local")
        mgmt_lead = make_user("Management Lead", "mgmt.lead@test.local")
        packaging_lead = make_user("Packaging Lead", "packaging.lead@test.local")
        other_dept_lead = make_user("Operations Lead", "operations.lead@test.local")
        inactive_lead = make_user("Inactive Lead", "inactive.lead@test.local", is_active=False)
        inactive_assignment_lead = make_user(
            "Inactive Assignment Lead", "inactive.assignment.lead@test.local"
        )
        admin = make_user("Administrator", "admin@test.local")
        inactive_user = make_user("Inactive User", "inactive@test.local", is_active=False)
        no_role_user = make_user("No Role User", "norole@test.local")

        assign(employee, "EMPLOYEE", "OPERATIONS")
        assign(employee2, "EMPLOYEE", "OPERATIONS")
        assign(mgmt_lead, "LEAD", "MANAGEMENT", "FIRST_APPROVAL")
        assign(packaging_lead, "LEAD", "PACKAGING", "PACKAGING_APPROVAL")
        assign(other_dept_lead, "LEAD", "OPERATIONS", "FIRST_APPROVAL")
        assign(inactive_lead, "LEAD", "MANAGEMENT", "FIRST_APPROVAL")
        assign(
            inactive_assignment_lead,
            "LEAD",
            "MANAGEMENT",
            "FIRST_APPROVAL",
            is_active=False,
        )
        assign(admin, "ADMIN")
        assign(inactive_user, "EMPLOYEE", "OPERATIONS")

        customer = Customer(customer_code="CUST-T-01", name="Test Customer", is_active=True)
        product = Product(
            product_code="PRD-T-01",
            name="Test Product",
            unit_of_measure="kg",
            default_unit_price="10.00",
            currency="USD",
            is_active=True,
        )
        db.session.add_all([customer, product])
        db.session.flush()

        def make_order(order_number, created_by, status, version):
            order = Order(
                order_number=order_number,
                customer_id=customer.id,
                created_by_user_id=created_by.id,
                status=status,
                currency="USD",
                subtotal="100.00",
                total_amount="100.00",
                version=version,
            )
            db.session.add(order)
            db.session.flush()
            order.items.append(
                OrderItem(
                    product_id=product.id,
                    product_code_snapshot=product.product_code,
                    product_name_snapshot=product.name,
                    quantity="10",
                    unit_of_measure_snapshot=product.unit_of_measure,
                    unit_price_snapshot="10.00",
                    line_total="100.00",
                )
            )
            db.session.flush()
            return order

        draft_own = make_order("ORD-TEST-0001", employee, "DRAFT", 1)
        draft_other = make_order("ORD-TEST-0002", employee2, "DRAFT", 1)
        pending_first = make_order("ORD-TEST-0003", employee, "PENDING_FIRST_APPROVAL", 2)
        pending_packaging = make_order(
            "ORD-TEST-0004", employee, "PENDING_PACKAGING_APPROVAL", 3
        )

        stage_first = ApprovalStage(
            order_id=pending_first.id,
            stage_code="FIRST_APPROVAL",
            department_id=departments["MANAGEMENT"].id,
            status="PENDING",
            sequence_number=1,
            order_version=pending_first.version,
        )
        stage_packaging = ApprovalStage(
            order_id=pending_packaging.id,
            stage_code="PACKAGING_APPROVAL",
            department_id=departments["PACKAGING"].id,
            status="PENDING",
            sequence_number=1,
            order_version=pending_packaging.version,
        )
        db.session.add_all([stage_first, stage_packaging])
        db.session.flush()

        assignment_ids = {}

        def assign_stage(stage, user, key, status="ACTIVE"):
            assignment = ApprovalAssignment(
                approval_stage_id=stage.id,
                approver_user_id=user.id,
                assignment_status=status,
            )
            db.session.add(assignment)
            db.session.flush()
            assignment_ids[key] = assignment.id
            return assignment

        assign_stage(stage_first, mgmt_lead, "mgmt_first")
        assign_stage(stage_first, admin, "admin_first")
        assign_stage(stage_first, packaging_lead, "packaging_first")
        assign_stage(stage_first, other_dept_lead, "other_dept_first")
        assign_stage(stage_first, inactive_lead, "inactive_lead_first")
        assign_stage(stage_first, inactive_assignment_lead, "inactive_assignment_first")
        assign_stage(stage_packaging, packaging_lead, "packaging_stage")

        db.session.commit()

        data = {
            "departments": {code: d.id for code, d in departments.items()},
            "roles": {name: r.id for name, r in roles.items()},
            "customer_id": customer.id,
            "product_id": product.id,
            "orders": {
                "draft_own": draft_own.id,
                "draft_other": draft_other.id,
                "pending_first": pending_first.id,
                "pending_packaging": pending_packaging.id,
            },
            "stages": {
                "first": stage_first.id,
                "packaging": stage_packaging.id,
            },
            "assignment_ids": assignment_ids,
            "users": {
                "employee": employee.id,
                "employee2": employee2.id,
                "mgmt_lead": mgmt_lead.id,
                "packaging_lead": packaging_lead.id,
                "other_dept_lead": other_dept_lead.id,
                "inactive_lead": inactive_lead.id,
                "inactive_assignment_lead": inactive_assignment_lead.id,
                "admin": admin.id,
                "inactive_user": inactive_user.id,
                "no_role_user": no_role_user.id,
            },
            "emails": {
                "employee": employee.email,
                "employee2": employee2.email,
                "mgmt_lead": mgmt_lead.email,
                "packaging_lead": packaging_lead.email,
                "other_dept_lead": other_dept_lead.email,
                "inactive_lead": inactive_lead.email,
                "inactive_assignment_lead": inactive_assignment_lead.email,
                "admin": admin.email,
                "inactive_user": inactive_user.email,
                "no_role_user": no_role_user.email,
            },
            "password": TEST_PASSWORD,
        }
    return data


def login(client, email, password=TEST_PASSWORD):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )
