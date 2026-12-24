from werkzeug.security import check_password_hash

from app.extensions import db
from app.models import (
    ApprovalAssignment,
    ApprovalStage,
    AuditLog,
    Department,
    Order,
    User,
    UserRoleAssignment,
)
from app.routes.auth import _is_safe_redirect
from app.services.authentication_service import verify_password
from app.services.authorization_service import AuthorizationService

from conftest import TEST_PASSWORD, login


def _order_payload(seed, **overrides):
    data = {
        "customer_id": str(seed["customer_id"]),
        "product_id": [str(seed["product_id"])],
        "quantity": ["2"],
        "currency": "USD",
        "customer_reference": "REF-TEST",
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------------------
# Login and logout
# ---------------------------------------------------------------------------


def test_successful_login_and_logout_with_audit(app, client, seed):
    response = login(client, "employee@test.local")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard")

    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    assert b"Employee One" in dashboard.data

    with app.app_context():
        user_id = seed["users"]["employee"]
        user = db.session.get(User, user_id)
        assert user.password_hash != TEST_PASSWORD
        assert check_password_hash(user.password_hash, TEST_PASSWORD)
        assert AuditLog.query.filter_by(
            action="LOGIN_SUCCESS", actor_user_id=user_id
        ).count() == 1

    response = client.post("/logout")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")

    assert client.get("/dashboard").status_code == 302

    with app.app_context():
        assert AuditLog.query.filter_by(
            action="LOGOUT", actor_user_id=seed["users"]["employee"]
        ).count() == 1


def test_login_is_case_insensitive_for_email(client, seed):
    response = login(client, "  EMPLOYEE@test.local  ")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard")


def test_invalid_login_credentials_are_rejected(app, client, seed):
    wrong_password = login(client, "employee@test.local", "wrong-password")
    assert wrong_password.status_code == 401
    assert b"Invalid email or password." in wrong_password.data

    unknown_email = login(client, "nobody@test.local")
    assert unknown_email.status_code == 401
    assert b"Invalid email or password." in unknown_email.data

    empty_password = login(client, "employee@test.local", "")
    assert empty_password.status_code == 400

    assert client.get("/dashboard").status_code == 302

    with app.app_context():
        assert AuditLog.query.filter_by(action="LOGIN_SUCCESS").count() == 0


def test_user_without_role_can_login_but_has_no_permissions(app, client, seed):
    response = login(client, "norole@test.local")
    assert response.status_code == 302
    assert client.get("/dashboard").status_code == 200

    with app.app_context():
        user_id = seed["users"]["no_role_user"]
        assert AuthorizationService.get_assignments(user_id) == []
        assert not AuthorizationService.can_access_admin(user_id)
        assert not AuthorizationService.can_create_order(user_id)
        assert not AuthorizationService.can_view_order(
            user_id, seed["orders"]["draft_other"]
        )


def test_login_redirect_uses_only_safe_next_urls(client, seed):
    safe = client.post(
        "/login?next=/orders",
        data={"email": "employee@test.local", "password": TEST_PASSWORD},
    )
    assert safe.status_code == 302
    assert safe.headers["Location"].endswith("/orders")

    client.post("/logout")

    external = client.post(
        "/login?next=https://evil.example/",
        data={"email": "employee@test.local", "password": TEST_PASSWORD},
    )
    assert external.status_code == 302
    assert external.headers["Location"].endswith("/dashboard")

    client.post("/logout")

    protocol_relative = client.post(
        "/login?next=//evil.example/",
        data={"email": "employee@test.local", "password": TEST_PASSWORD},
    )
    assert protocol_relative.status_code == 302
    assert protocol_relative.headers["Location"].endswith("/dashboard")


# ---------------------------------------------------------------------------
# Unauthenticated access
# ---------------------------------------------------------------------------


def test_unauthenticated_users_are_redirected_to_login(client, seed):
    order_id = seed["orders"]["pending_first"]
    protected = [
        ("GET", "/dashboard"),
        ("GET", "/orders"),
        ("GET", f"/orders/{order_id}"),
        ("GET", "/orders/new"),
        ("GET", f"/orders/{order_id}/edit"),
        ("POST", f"/orders/{order_id}/submit"),
        ("GET", "/admin"),
        ("GET", "/admin/users"),
        ("GET", "/admin/departments"),
        ("GET", "/admin/products"),
        ("GET", "/admin/customers"),
        ("GET", "/admin/audit"),
        ("GET", "/admin/email-logs"),
        ("GET", "/admin/config"),
        ("POST", "/logout"),
    ]
    for method, path in protected:
        response = client.open(path, method=method)
        assert response.status_code == 302, (method, path)
        assert "/login" in response.headers["Location"], (method, path)


def test_public_routes_remain_accessible(client):
    assert client.get("/health").status_code == 200
    assert client.get("/login").status_code == 200
    response = client.get("/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


# ---------------------------------------------------------------------------
# Employee boundaries
# ---------------------------------------------------------------------------


def test_employee_can_view_own_orders_and_create_draft(app, client, seed):
    login(client, "employee@test.local")

    own_detail = client.get(f"/orders/{seed['orders']['draft_own']}")
    assert own_detail.status_code == 200
    assert b"ORD-TEST-0001" in own_detail.data

    orders_list = client.get("/orders")
    assert orders_list.status_code == 200
    assert b"ORD-TEST-0001" in orders_list.data
    assert b"ORD-TEST-0003" in orders_list.data
    assert b"ORD-TEST-0004" in orders_list.data
    assert b"ORD-TEST-0002" not in orders_list.data

    assert client.get("/orders/new").status_code == 200

    with app.app_context():
        before = Order.query.count()
    created = client.post("/orders/new", data=_order_payload(seed))
    assert created.status_code == 302
    with app.app_context():
        assert Order.query.count() == before + 1
        new_order = Order.query.order_by(Order.id.desc()).first()
        assert new_order.created_by_user_id == seed["users"]["employee"]
        assert new_order.status == "DRAFT"


def test_employee_cannot_view_another_employees_order(app, client, seed):
    login(client, "employee@test.local")

    response = client.get(f"/orders/{seed['orders']['draft_other']}")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/orders")

    followed = client.get(
        f"/orders/{seed['orders']['draft_other']}", follow_redirects=True
    )
    assert b"ORD-TEST-0002" not in followed.data


def test_employee_cannot_edit_or_submit_another_employees_draft(app, client, seed):
    login(client, "employee@test.local")
    draft_id = seed["orders"]["draft_other"]

    edit = client.post(
        f"/orders/{draft_id}/edit",
        data=_order_payload(seed, customer_reference="HACKED", quantity=["99"]),
    )
    assert edit.status_code == 302

    submit = client.post(f"/orders/{draft_id}/submit")
    assert submit.status_code == 302

    with app.app_context():
        order = db.session.get(Order, draft_id)
        assert order.status == "DRAFT"
        assert order.version == 1
        assert order.customer_reference is None
        assert order.stages == []


def test_employee_cannot_access_admin_screens(app, client, seed):
    login(client, "employee@test.local")

    for path in (
        "/admin",
        "/admin/users",
        "/admin/users/new",
        "/admin/departments",
        "/admin/products",
        "/admin/customers",
        "/admin/audit",
        "/admin/email-logs",
        "/admin/config",
    ):
        response = client.get(path)
        assert response.status_code == 403, path

    target_id = seed["users"]["employee2"]
    toggle = client.post(f"/admin/users/{target_id}/toggle")
    assert toggle.status_code == 403
    with app.app_context():
        assert db.session.get(User, target_id).is_active is True


def test_employee_cannot_approve_any_stage(app, client, seed):
    login(client, "employee@test.local")
    employee_id = seed["users"]["employee"]

    with app.app_context():
        stage_id = seed["stages"]["first"]
        assert not AuthorizationService.can_approve_stage(
            employee_id,
            department_id=seed["departments"]["MANAGEMENT"],
            stage_code="FIRST_APPROVAL",
        )
        assert not AuthorizationService.can_decide_stage(employee_id, stage_id)
        assert not AuthorizationService.can_access_admin(employee_id)

    # No approval decision route is exposed in this phase.
    assert client.post(f"/orders/{seed['orders']['pending_first']}/approve").status_code in (
        404,
        405,
    )


# ---------------------------------------------------------------------------
# Lead department and scope restrictions
# ---------------------------------------------------------------------------


def test_lead_can_view_only_assigned_stage_orders(app, client, seed):
    login(client, "mgmt.lead@test.local")

    assigned = client.get(f"/orders/{seed['orders']['pending_first']}")
    assert assigned.status_code == 200
    assert b"ORD-TEST-0003" in assigned.data

    not_assigned = client.get(f"/orders/{seed['orders']['pending_packaging']}")
    assert not_assigned.status_code == 302

    draft = client.get(f"/orders/{seed['orders']['draft_other']}")
    assert draft.status_code == 302

    orders_list = client.get("/orders")
    assert b"ORD-TEST-0003" in orders_list.data
    assert b"ORD-TEST-0004" not in orders_list.data
    assert b"ORD-TEST-0002" not in orders_list.data


def test_lead_cannot_access_admin_screens(client, seed):
    login(client, "mgmt.lead@test.local")
    assert client.get("/admin").status_code == 403
    assert client.get("/admin/users").status_code == 403
    assert client.get("/admin/audit").status_code == 403


def test_lead_can_decide_only_assigned_pending_stage(app, seed):
    with app.app_context():
        assert AuthorizationService.can_decide_stage(
            seed["users"]["mgmt_lead"], seed["stages"]["first"]
        )
        assert AuthorizationService.can_decide_stage(
            seed["users"]["packaging_lead"], seed["stages"]["packaging"]
        )


def test_lead_cannot_decide_stage_outside_department_or_scope(app, seed):
    with app.app_context():
        stage_first = seed["stages"]["first"]
        stage_packaging = seed["stages"]["packaging"]

        assert not AuthorizationService.can_decide_stage(
            seed["users"]["mgmt_lead"], stage_packaging
        )
        assert not AuthorizationService.can_decide_stage(
            seed["users"]["packaging_lead"], stage_first
        )
        assert not AuthorizationService.can_decide_stage(
            seed["users"]["other_dept_lead"], stage_first
        )

        assert not AuthorizationService.can_approve_stage(
            seed["users"]["mgmt_lead"],
            department_id=seed["departments"]["PACKAGING"],
            stage_code="PACKAGING_APPROVAL",
        )
        assert not AuthorizationService.can_approve_stage(
            seed["users"]["mgmt_lead"],
            department_id=seed["departments"]["MANAGEMENT"],
            stage_code="PACKAGING_APPROVAL",
        )
        assert not AuthorizationService.can_approve_stage(
            seed["users"]["packaging_lead"],
            department_id=seed["departments"]["MANAGEMENT"],
            stage_code="FIRST_APPROVAL",
        )
        assert not AuthorizationService.can_approve_stage(
            seed["users"]["other_dept_lead"],
            department_id=seed["departments"]["MANAGEMENT"],
            stage_code="FIRST_APPROVAL",
        )


def test_lead_cannot_decide_stale_or_decided_stage(app, seed):
    with app.app_context():
        lead_id = seed["users"]["mgmt_lead"]
        stage_first_id = seed["stages"]["first"]
        stage = db.session.get(
            __import__("app.models", fromlist=["ApprovalStage"]).ApprovalStage,
            stage_first_id,
        )
        order = db.session.get(Order, stage.order_id)

        stage.status = "APPROVED"
        db.session.commit()
        assert not AuthorizationService.can_decide_stage(lead_id, stage_first_id)

        stage.status = "PENDING"
        order.version = order.version + 1
        db.session.commit()
        assert not AuthorizationService.can_decide_stage(lead_id, stage_first_id)

        order.version = stage.order_version
        order.status = "DRAFT"
        db.session.commit()
        assert not AuthorizationService.can_decide_stage(lead_id, stage_first_id)


def test_lead_cannot_decide_when_stage_assignment_is_inactive(app, seed):
    with app.app_context():
        from app.models import ApprovalAssignment

        assignment = db.session.get(
            ApprovalAssignment, seed["assignment_ids"]["mgmt_first"]
        )
        assignment.assignment_status = "SUPERSEDED"
        db.session.commit()

        assert not AuthorizationService.can_decide_stage(
            seed["users"]["mgmt_lead"], seed["stages"]["first"]
        )


def test_lead_cannot_create_order_unless_also_employee(app, client, seed):
    login(client, "mgmt.lead@test.local")
    lead_id = seed["users"]["mgmt_lead"]

    with app.app_context():
        assert not AuthorizationService.can_create_order(lead_id)
    assert client.get("/orders/new").status_code == 302

    client.post("/logout")
    with app.app_context():
        db.session.add(
            UserRoleAssignment(
                user_id=lead_id,
                role_id=seed["roles"]["EMPLOYEE"],
                department_id=seed["departments"]["OPERATIONS"],
                is_active=True,
            )
        )
        db.session.commit()
        assert AuthorizationService.can_create_order(lead_id)

    login(client, "mgmt.lead@test.local")
    assert client.get("/orders/new").status_code == 200


# ---------------------------------------------------------------------------
# Admin permissions and separation from approval authority
# ---------------------------------------------------------------------------


def test_admin_can_access_admin_screens_and_view_all_orders(client, seed):
    login(client, "admin@test.local")

    for path in (
        "/admin",
        "/admin/users",
        "/admin/users/new",
        f"/admin/users/{seed['users']['employee']}/edit",
        "/admin/departments",
        "/admin/products",
        "/admin/customers",
        "/admin/audit",
        "/admin/email-logs",
        "/admin/config",
    ):
        response = client.get(path)
        assert response.status_code == 200, path

    for order_id in seed["orders"].values():
        assert client.get(f"/orders/{order_id}").status_code == 200

    orders_list = client.get("/orders")
    for number in (
        b"ORD-TEST-0001",
        b"ORD-TEST-0002",
        b"ORD-TEST-0003",
        b"ORD-TEST-0004",
    ):
        assert number in orders_list.data


def test_admin_does_not_gain_order_creation_or_employee_actions(app, client, seed):
    login(client, "admin@test.local")
    admin_id = seed["users"]["admin"]

    with app.app_context():
        assert not AuthorizationService.can_create_order(admin_id)

    assert client.get("/orders/new").status_code == 302

    with app.app_context():
        before = Order.query.count()
    response = client.post("/orders/new", data=_order_payload(seed))
    assert response.status_code == 302
    with app.app_context():
        assert Order.query.count() == before

    draft_id = seed["orders"]["draft_other"]
    client.post(f"/orders/{draft_id}/edit", data=_order_payload(seed, notes="adminedit"))
    client.post(f"/orders/{draft_id}/submit")
    with app.app_context():
        order = db.session.get(Order, draft_id)
        assert order.status == "DRAFT"
        assert order.notes is None
        assert order.stages == []


def test_admin_cannot_approve_order_merely_because_admin(app, seed):
    with app.app_context():
        admin_id = seed["users"]["admin"]
        stage_first_id = seed["stages"]["first"]

        assert AuthorizationService.can_access_admin(admin_id)
        # Fixture gives the admin an ACTIVE stage assignment to prove that
        # ADMIN role and assignment alone still do not grant approval authority.
        assert not AuthorizationService.can_approve_stage(
            admin_id,
            department_id=seed["departments"]["MANAGEMENT"],
            stage_code="FIRST_APPROVAL",
        )
        assert not AuthorizationService.can_decide_stage(admin_id, stage_first_id)


def test_admin_config_page_does_not_expose_secrets(client, seed):
    login(client, "admin@test.local")
    response = client.get("/admin/config")
    assert response.status_code == 200
    assert b"test-secret-value-do-not-show" not in response.data
    assert b"SECRET_KEY" not in response.data


def test_admin_can_manage_users_and_role_assignments(app, client, seed):
    login(client, "admin@test.local")

    created = client.post(
        "/admin/users/new",
        data={
            "full_name": "New Employee",
            "email": "new.employee@test.local",
            "password": TEST_PASSWORD,
            "is_active": "on",
        },
    )
    assert created.status_code == 302
    assert "/admin/users/" in created.headers["Location"]

    with app.app_context():
        user = User.query.filter_by(email="new.employee@test.local").first()
        assert user is not None
        assert user.password_hash != TEST_PASSWORD
        assert verify_password(user.password_hash, TEST_PASSWORD)
        new_user_id = user.id

        role_assign = client.post(
            f"/admin/users/{new_user_id}/assignments",
            data={
                "role_name": "LEAD",
                "department_id": str(seed["departments"]["MANAGEMENT"]),
                "approval_scope": "FIRST_APPROVAL",
            },
        )
        assert role_assign.status_code == 302
        assert len(AuthorizationService.get_assignments(new_user_id)) == 1
        assert AuthorizationService.can_decide_stage(
            new_user_id, seed["stages"]["first"]
        ) is False  # has scope but no stage assignment

        invalid_lead = client.post(
            f"/admin/users/{new_user_id}/assignments",
            data={
                "role_name": "LEAD",
                "department_id": str(seed["departments"]["MANAGEMENT"]),
                "approval_scope": "",
            },
        )
        assert invalid_lead.status_code == 302

        toggle = client.post(f"/admin/users/{new_user_id}/toggle")
        assert toggle.status_code == 302
        assert db.session.get(User, new_user_id).is_active is False

        assert AuditLog.query.filter_by(action="ADMIN_USER_CREATED").count() == 1
        assert (
            AuditLog.query.filter_by(action="ADMIN_ROLE_ASSIGNMENT_ADDED").count() == 1
        )
        assert (
            AuditLog.query.filter_by(
                action="ADMIN_USER_ACTIVATION_CHANGED"
            ).count()
            == 1
        )

    client.post("/logout")
    assert login(client, "new.employee@test.local").status_code == 401


def test_admin_can_manage_departments_products_and_customers(app, client, seed):
    login(client, "admin@test.local")

    assert client.post(
        "/admin/departments/new",
        data={"code": "QUALITY", "name": "Quality", "is_active": "on"},
    ).status_code == 302
    assert client.post(
        "/admin/products/new",
        data={
            "product_code": "PRD-NEW",
            "name": "New Product",
            "unit_of_measure": "box",
            "default_unit_price": "12.50",
            "currency": "USD",
            "is_active": "on",
        },
    ).status_code == 302
    assert client.post(
        "/admin/customers/new",
        data={
            "customer_code": "CUST-NEW",
            "name": "New Customer",
            "contact_email": "buyer@test.local",
            "is_active": "on",
        },
    ).status_code == 302

    with app.app_context():
        from app.models import Department, Product, Customer

        department = Department.query.filter_by(code="QUALITY").first()
        product = Product.query.filter_by(product_code="PRD-NEW").first()
        customer = Customer.query.filter_by(customer_code="CUST-NEW").first()
        assert department is not None
        assert product is not None and str(product.default_unit_price) == "12.50"
        assert customer is not None

        assert client.post(
            f"/admin/departments/{department.id}/edit",
            data={"code": "QUALITY", "name": "Quality Assurance"},
        ).status_code == 302
        assert client.post(
            f"/admin/products/{product.id}/edit",
            data={
                "product_code": "PRD-NEW",
                "name": "Renamed Product",
                "unit_of_measure": "box",
                "default_unit_price": "12.50",
                "currency": "USD",
                "is_active": "on",
            },
        ).status_code == 302
        assert client.post(
            f"/admin/customers/{customer.id}/edit",
            data={"customer_code": "CUST-NEW", "name": "Renamed Customer"},
        ).status_code == 302

        db.session.expire_all()
        assert db.session.get(Department, department.id).name == "Quality Assurance"
        assert db.session.get(Product, product.id).name == "Renamed Product"
        assert db.session.get(Customer, customer.id).is_active is False

        assert AuditLog.query.filter_by(action="ADMIN_DEPARTMENT_CREATED").count() == 1
        assert AuditLog.query.filter_by(action="ADMIN_PRODUCT_CREATED").count() == 1
        assert AuditLog.query.filter_by(action="ADMIN_CUSTOMER_CREATED").count() == 1


def test_admin_audit_and_email_logs_are_read_only(app, client, seed):
    login(client, "admin@test.local")

    assert client.get("/admin/audit").status_code == 200
    assert client.get("/admin/email-logs").status_code == 200
    assert client.post("/admin/audit").status_code == 405
    assert client.post("/admin/email-logs").status_code == 405


# ---------------------------------------------------------------------------
# Inactive users
# ---------------------------------------------------------------------------


def test_inactive_user_cannot_log_in_and_no_session_is_created(app, client, seed):
    response = login(client, "inactive@test.local")
    assert response.status_code == 401
    assert b"Invalid email or password." in response.data
    assert client.get("/dashboard").status_code == 302

    with app.app_context():
        assert AuditLog.query.filter_by(action="LOGIN_SUCCESS").count() == 0


def test_disabling_active_user_revokes_existing_session(app, client, seed):
    login(client, "employee@test.local")
    assert client.get("/dashboard").status_code == 200

    user_id = seed["users"]["employee"]
    with app.app_context():
        user = db.session.get(User, user_id)
        user.is_active = False
        db.session.commit()

    response = client.get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert client.get("/orders").status_code == 302


def test_inactive_user_has_no_role_permissions(app, seed):
    with app.app_context():
        user_id = seed["users"]["inactive_user"]
        assert AuthorizationService.get_assignments(user_id) == []
        assert not AuthorizationService.can_create_order(user_id)
        assert not AuthorizationService.can_view_order(
            user_id, seed["orders"]["draft_other"]
        )

        query = AuthorizationService.apply_order_visibility(
            Order.query, user_id
        )
        assert query.all() == []


def test_inactive_or_inactive_assignment_leads_cannot_decide(app, seed):
    with app.app_context():
        assert not AuthorizationService.can_decide_stage(
            seed["users"]["inactive_lead"], seed["stages"]["first"]
        )
        assert not AuthorizationService.can_decide_stage(
            seed["users"]["inactive_assignment_lead"], seed["stages"]["first"]
        )
        assert not AuthorizationService.can_approve_stage(
            seed["users"]["inactive_lead"],
            department_id=seed["departments"]["MANAGEMENT"],
            stage_code="FIRST_APPROVAL",
        )
        assert not AuthorizationService.can_approve_stage(
            seed["users"]["inactive_assignment_lead"],
            department_id=seed["departments"]["MANAGEMENT"],
            stage_code="FIRST_APPROVAL",
        )


def test_inactive_lead_cannot_log_in(app, client, seed):
    response = login(client, "inactive.lead@test.local")
    assert response.status_code == 401
    assert client.get("/dashboard").status_code == 302


# ---------------------------------------------------------------------------
# Phase 2 corrections: lead visibility consistency
# ---------------------------------------------------------------------------


def test_lead_visibility_requires_active_lead_role_assignment(app, client, seed):
    lead_id = seed["users"]["mgmt_lead"]
    order_id = seed["orders"]["pending_first"]

    login(client, "mgmt.lead@test.local")
    assert client.get(f"/orders/{order_id}").status_code == 200

    with app.app_context():
        assignment = UserRoleAssignment.query.filter_by(
            user_id=lead_id,
            role_id=seed["roles"]["LEAD"],
            department_id=seed["departments"]["MANAGEMENT"],
            approval_scope="FIRST_APPROVAL",
        ).first()
        assignment.is_active = False
        db.session.commit()

        assert not AuthorizationService.can_view_order(lead_id, order_id)
        assert not AuthorizationService.can_decide_stage(
            lead_id, seed["stages"]["first"]
        )
        visible = AuthorizationService.apply_order_visibility(
            Order.query, lead_id
        ).all()
        assert [order.id for order in visible] == []

    detail = client.get(f"/orders/{order_id}")
    assert detail.status_code == 302
    assert detail.headers["Location"].endswith("/orders")
    orders_list = client.get("/orders")
    assert b"ORD-TEST-0003" not in orders_list.data


def test_lead_visibility_requires_active_department(app, client, seed):
    lead_id = seed["users"]["mgmt_lead"]
    order_id = seed["orders"]["pending_first"]

    login(client, "mgmt.lead@test.local")
    assert client.get(f"/orders/{order_id}").status_code == 200

    with app.app_context():
        department = db.session.get(Department, seed["departments"]["MANAGEMENT"])
        department.is_active = False
        db.session.commit()

        assert not AuthorizationService.can_view_order(lead_id, order_id)
        assert not AuthorizationService.can_approve_stage(
            lead_id,
            department_id=seed["departments"]["MANAGEMENT"],
            stage_code="FIRST_APPROVAL",
        )
        assert not AuthorizationService.can_decide_stage(
            lead_id, seed["stages"]["first"]
        )
        visible = AuthorizationService.apply_order_visibility(
            Order.query, lead_id
        ).all()
        assert [order.id for order in visible] == []

        # Legitimate employee and administrator access is preserved.
        assert AuthorizationService.can_view_order(
            seed["users"]["employee"], order_id
        )
        assert AuthorizationService.can_view_order(seed["users"]["admin"], order_id)

    detail = client.get(f"/orders/{order_id}")
    assert detail.status_code == 302
    orders_list = client.get("/orders")
    assert b"ORD-TEST-0003" not in orders_list.data

    client.post("/logout")
    login(client, "employee@test.local")
    assert b"ORD-TEST-0003" in client.get("/orders").data


def test_stale_approval_assignment_does_not_grant_lead_visibility(app, client, seed):
    lead_id = seed["users"]["mgmt_lead"]
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]
    assignment_id = seed["assignment_ids"]["mgmt_first"]

    login(client, "mgmt.lead@test.local")
    assert client.get(f"/orders/{order_id}").status_code == 200

    def assert_no_access():
        with app.app_context():
            assert not AuthorizationService.can_view_order(lead_id, order_id)
            assert not AuthorizationService.can_decide_stage(lead_id, stage_id)
            visible = AuthorizationService.apply_order_visibility(
                Order.query, lead_id
            ).all()
            assert order_id not in [order.id for order in visible]
        assert client.get(f"/orders/{order_id}").status_code == 302
        assert b"ORD-TEST-0003" not in client.get("/orders").data

    # Superseded stage assignment.
    with app.app_context():
        assignment = db.session.get(ApprovalAssignment, assignment_id)
        assignment.assignment_status = "SUPERSEDED"
        db.session.commit()
    assert_no_access()

    # Assignment active again, but stage already decided.
    with app.app_context():
        assignment = db.session.get(ApprovalAssignment, assignment_id)
        assignment.assignment_status = "ACTIVE"
        stage = db.session.get(ApprovalStage, stage_id)
        stage.status = "APPROVED"
        db.session.commit()
    assert_no_access()

    # Stage pending again, but order version no longer matches the stage.
    with app.app_context():
        stage = db.session.get(ApprovalStage, stage_id)
        stage.status = "PENDING"
        order = db.session.get(Order, order_id)
        order.version = order.version + 1
        db.session.commit()
    assert_no_access()


def test_lead_cannot_view_orders_outside_authorized_scope(app, seed):
    with app.app_context():
        mgmt_lead = seed["users"]["mgmt_lead"]
        packaging_lead = seed["users"]["packaging_lead"]
        other_dept_lead = seed["users"]["other_dept_lead"]

        assert AuthorizationService.can_view_order(
            mgmt_lead, seed["orders"]["pending_first"]
        )
        assert not AuthorizationService.can_view_order(
            mgmt_lead, seed["orders"]["pending_packaging"]
        )
        assert not AuthorizationService.can_view_order(
            mgmt_lead, seed["orders"]["draft_other"]
        )

        assert AuthorizationService.can_view_order(
            packaging_lead, seed["orders"]["pending_packaging"]
        )
        assert not AuthorizationService.can_view_order(
            packaging_lead, seed["orders"]["pending_first"]
        )
        assert not AuthorizationService.can_view_order(
            other_dept_lead, seed["orders"]["pending_first"]
        )

        visible = AuthorizationService.apply_order_visibility(
            Order.query, other_dept_lead
        ).all()
        assert visible == []


def test_safe_redirect_validation_unit_cases():
    for target in (
        "/",
        "/orders",
        "/orders?status=DRAFT",
        "/orders/1#items",
        "/admin/users",
    ):
        assert _is_safe_redirect(target), target

    for target in (
        None,
        "",
        "orders",
        "//evil.example",
        "///evil.example",
        "////evil.example",
        "/\\evil.example",
        "\\evil.example",
        "https://evil.example/",
        "http://evil.example/",
        "javascript:alert(1)",
        "data:text/html,hello",
        " / /evil.example",
        "//",
        "/orders\r\nLocation: https://evil.example",
        "/orders\t/evil",
    ):
        assert not _is_safe_redirect(target), repr(target)


def test_login_rejects_unsafe_redirect_variants(client, seed):
    for target in (
        "///evil.example",
        "/\\evil.example",
        "//evil.example/path",
        "javascript:alert(1)",
        "https://evil.example/orders",
    ):
        response = client.post(
            "/login",
            query_string={"next": target},
            data={"email": "employee@test.local", "password": TEST_PASSWORD},
        )
        assert response.status_code == 302, target
        assert response.headers["Location"].endswith("/dashboard"), target
        client.post("/logout")

    safe = client.post(
        "/login",
        query_string={"next": "/orders?status=DRAFT"},
        data={"email": "employee@test.local", "password": TEST_PASSWORD},
    )
    assert safe.status_code == 302
    assert safe.headers["Location"].endswith("/orders?status=DRAFT")
