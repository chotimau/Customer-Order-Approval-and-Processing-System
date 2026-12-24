import json
from decimal import Decimal

import pytest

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
    User,
    UserRoleAssignment,
)
from app.services.authorization_service import AuthorizationService
from app.services.order_service import OrderService

from conftest import login


def _payload(seed, **overrides):
    data = {
        "customer_id": str(seed["customer_id"]),
        "product_id": [str(seed["product_id"])],
        "quantity": ["2"],
        "currency": "USD",
        "customer_reference": "REF-1",
        "notes": "Test notes",
        "requested_delivery_date": "2027-01-15",
    }
    data.update(overrides)
    return data


def _add_product(app, *, code="PRD-T-02", name="Second Product", unit="drum", price="5.00", active=True):
    with app.app_context():
        product = Product(
            product_code=code,
            name=name,
            unit_of_measure=unit,
            default_unit_price=Decimal(price) if price is not None else None,
            currency="USD" if price is not None else None,
            is_active=active,
        )
        db.session.add(product)
        db.session.commit()
        return product.id


def _add_customer(app, *, code="CUST-T-02", name="Second Customer", active=True):
    with app.app_context():
        customer = Customer(customer_code=code, name=name, is_active=active)
        db.session.add(customer)
        db.session.commit()
        return customer.id


def _disable_extra_first_approver(app, seed):
    """Leave the Management lead as the only active first approver."""
    with app.app_context():
        assignment = UserRoleAssignment.query.filter_by(
            user_id=seed["users"]["other_dept_lead"],
            approval_scope="FIRST_APPROVAL",
        ).first()
        assignment.is_active = False
        db.session.commit()


# ---------------------------------------------------------------------------
# Creating drafts
# ---------------------------------------------------------------------------


def test_employee_creates_draft_with_multiple_items_and_server_totals(app, client, seed):
    second_product_id = _add_product(app, price="5.00")

    login(client, "employee@test.local")
    response = client.post(
        "/orders/new",
        data=_payload(
            seed,
            product_id=[str(seed["product_id"]), str(second_product_id)],
            quantity=["2.5", "3"],
            customer_reference="REF-MULTI",
            notes="Two lines",
            requested_delivery_date="2027-01-15",
        ),
    )
    assert response.status_code == 302
    assert "/orders/" in response.headers["Location"]

    with app.app_context():
        order = Order.query.order_by(Order.id.desc()).first()
        assert order.status == "DRAFT"
        assert order.created_by_user_id == seed["users"]["employee"]
        assert order.customer_id == seed["customer_id"]
        assert order.customer_reference == "REF-MULTI"
        assert order.notes == "Two lines"
        assert order.requested_delivery_date == "2027-01-15"
        assert order.version == 1
        assert order.submitted_at is None
        assert order.stages == []

        items = order.items
        assert len(items) == 2
        first = next(i for i in items if i.product_id == seed["product_id"])
        second = next(i for i in items if i.product_id == second_product_id)
        assert first.product_code_snapshot == "PRD-T-01"
        assert first.product_name_snapshot == "Test Product"
        assert first.quantity == Decimal("2.500")
        assert first.unit_of_measure_snapshot == "kg"
        assert first.unit_price_snapshot == Decimal("10.00")
        assert first.line_total == Decimal("25.00")
        assert second.quantity == Decimal("3.000")
        assert second.unit_price_snapshot == Decimal("5.00")
        assert second.line_total == Decimal("15.00")
        assert order.subtotal == Decimal("40.00")
        assert order.total_amount == Decimal("40.00")

        audit = AuditLog.query.filter_by(action="ORDER_DRAFT_CREATED").one()
        assert audit.actor_user_id == seed["users"]["employee"]
        assert audit.entity_id == str(order.id)
        after = json.loads(audit.after_json)
        assert after["status"] == "DRAFT"
        assert after["total"] == "40.00"


def test_unpriced_product_does_not_invent_totals(app, client, seed):
    unpriced_id = _add_product(app, code="PRD-UNPRICED", name="Unpriced", price=None)

    login(client, "employee@test.local")
    response = client.post(
        "/orders/new",
        data=_payload(seed, product_id=[str(unpriced_id)], quantity=["4"]),
    )
    assert response.status_code == 302

    with app.app_context():
        order = Order.query.order_by(Order.id.desc()).first()
        assert order.subtotal is None
        assert order.total_amount is None
        line = order.items[0]
        assert line.unit_price_snapshot is None
        assert line.line_total is None


def test_client_supplied_names_prices_and_totals_are_ignored_by_service(app, seed):
    with app.app_context():
        order = OrderService.create_draft_order(
            customer_id=str(seed["customer_id"]),
            created_by_user_id=seed["users"]["employee"],
            items=[
                {
                    "product_id": seed["product_id"],
                    "quantity": "2",
                    "product_name": "Fake Product",
                    "product_code": "FAKE-1",
                    "unit_price": "0.01",
                    "line_total": "0.02",
                }
            ],
            request_id="req-test",
        )
        line = order.items[0]
        assert line.product_code_snapshot == "PRD-T-01"
        assert line.product_name_snapshot == "Test Product"
        assert line.unit_price_snapshot == Decimal("10.00")
        assert line.line_total == Decimal("20.00")
        assert order.total_amount == Decimal("20.00")


def test_create_form_lists_only_active_catalogue(app, client, seed):
    inactive_product_id = _add_product(
        app, code="PRD-OFF", name="Retired Product", active=False
    )
    inactive_customer_id = _add_customer(
        app, code="CUST-OFF", name="Retired Customer", active=False
    )

    login(client, "employee@test.local")
    response = client.get("/orders/new")
    assert response.status_code == 200
    assert b"Test Product" in response.data
    assert b"Test Customer" in response.data
    assert b"Retired Product" not in response.data
    assert b"Retired Customer" not in response.data

    with app.app_context():
        assert db.session.get(Product, inactive_product_id) is not None
        assert db.session.get(Customer, inactive_customer_id) is not None


# ---------------------------------------------------------------------------
# Draft editing and item management
# ---------------------------------------------------------------------------


def test_employee_edits_own_draft_and_changes_items(app, client, seed):
    second_product_id = _add_product(app, price="5.00")
    order_id = seed["orders"]["draft_own"]

    login(client, "employee@test.local")
    assert client.get(f"/orders/{order_id}/edit").status_code == 200

    updated = client.post(
        f"/orders/{order_id}/edit",
        data=_payload(
            seed,
            product_id=[str(seed["product_id"]), str(second_product_id)],
            quantity=["2", "10"],
            customer_reference="REF-UPDATED",
            notes="Changed items",
        ),
    )
    assert updated.status_code == 302
    assert updated.headers["Location"].endswith(f"/orders/{order_id}")

    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "DRAFT"
        assert order.version == 2
        assert order.customer_reference == "REF-UPDATED"
        assert order.notes == "Changed items"
        assert len(order.items) == 2
        assert order.total_amount == Decimal("70.00")
        assert AuditLog.query.filter_by(action="ORDER_DRAFT_UPDATED").count() == 1

    # Remove the second item and keep only the original product.
    removed = client.post(
        f"/orders/{order_id}/edit",
        data=_payload(
            seed,
            product_id=[str(seed["product_id"])],
            quantity=["1"],
            notes="Single item again",
        ),
    )
    assert removed.status_code == 302

    with app.app_context():
        db.session.expire_all()
        order = db.session.get(Order, order_id)
        assert len(order.items) == 1
        assert order.items[0].product_id == seed["product_id"]
        assert order.total_amount == Decimal("10.00")
        assert order.version == 3
        assert AuditLog.query.filter_by(action="ORDER_DRAFT_UPDATED").count() == 2


def test_employee_cannot_edit_another_employees_draft_via_route_or_service(app, client, seed):
    draft_other_id = seed["orders"]["draft_other"]

    login(client, "employee@test.local")
    response = client.post(
        f"/orders/{draft_other_id}/edit",
        data=_payload(seed, customer_reference="HACKED", notes="Hacked"),
    )
    assert response.status_code == 302
    assert client.get(f"/orders/{draft_other_id}/edit").status_code == 302

    with app.app_context():
        order = db.session.get(Order, draft_other_id)
        assert order.version == 1
        assert order.customer_reference is None
        assert order.notes is None
        assert order.status == "DRAFT"

        with pytest.raises(ValueError, match="created this draft"):
            OrderService.update_draft_order(
                order_id=draft_other_id,
                actor_user_id=seed["users"]["employee"],
                customer_id=seed["customer_id"],
                items=[{"product_id": seed["product_id"], "quantity": "1"}],
            )
        db.session.rollback()
        assert AuditLog.query.filter_by(action="ORDER_DRAFT_UPDATED").count() == 0


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_inactive_customer_is_rejected_on_create_and_update(app, client, seed):
    login(client, "employee@test.local")
    with app.app_context():
        customer = db.session.get(Customer, seed["customer_id"])
        customer.is_active = False
        db.session.commit()
        before = Order.query.count()

    created = client.post("/orders/new", data=_payload(seed))
    assert created.status_code == 200
    assert b"Invalid or inactive customer." in created.data
    with app.app_context():
        assert Order.query.count() == before

    # Reactivate to create a valid draft, then deactivate and try to edit.
    with app.app_context():
        customer = db.session.get(Customer, seed["customer_id"])
        customer.is_active = True
        db.session.commit()

    client.post("/orders/new", data=_payload(seed, customer_reference="ORIGINAL"))
    with app.app_context():
        order = Order.query.order_by(Order.id.desc()).first()
        order_id = order.id
        customer = db.session.get(Customer, seed["customer_id"])
        customer.is_active = False
        db.session.commit()

    edit = client.post(
        f"/orders/{order_id}/edit",
        data=_payload(seed, customer_reference="CHANGED"),
    )
    assert edit.status_code == 200
    assert b"Invalid or inactive customer." in edit.data
    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.customer_reference == "ORIGINAL"
        assert order.version == 1


def test_inactive_product_is_rejected(app, client, seed):
    inactive_product_id = _add_product(
        app, code="PRD-INACTIVE", name="Inactive Product", active=False
    )

    login(client, "employee@test.local")
    with app.app_context():
        before = Order.query.count()
    response = client.post(
        "/orders/new",
        data=_payload(seed, product_id=[str(inactive_product_id)]),
    )
    assert response.status_code == 200
    assert b"product is invalid or inactive." in response.data
    with app.app_context():
        assert Order.query.count() == before

    draft_id = seed["orders"]["draft_own"]
    with app.app_context():
        product = db.session.get(Product, seed["product_id"])
        product.is_active = False
        db.session.commit()
    edit = client.post(f"/orders/{draft_id}/edit", data=_payload(seed))
    assert edit.status_code == 200
    assert b"product is invalid or inactive." in edit.data
    with app.app_context():
        order = db.session.get(Order, draft_id)
        assert order.version == 1
        assert len(order.items) == 1


@pytest.mark.parametrize(
    "quantity",
    ["", "abc", "0", "-1", "-0.001", "1.2345", "nan", "inf"],
)
def test_invalid_quantities_are_rejected(app, client, seed, quantity):
    login(client, "employee@test.local")
    with app.app_context():
        before = Order.query.count()
    response = client.post(
        "/orders/new", data=_payload(seed, quantity=[quantity])
    )
    assert response.status_code == 200
    with app.app_context():
        assert Order.query.count() == before


def test_missing_or_malformed_items_are_rejected(app, client, seed):
    login(client, "employee@test.local")
    with app.app_context():
        before = Order.query.count()

    no_items = client.post("/orders/new", data=_payload(seed, product_id=[], quantity=[]))
    assert no_items.status_code == 200
    assert b"at least one line item" in no_items.data

    blank_row = client.post(
        "/orders/new", data=_payload(seed, product_id=[""], quantity=[""])
    )
    assert blank_row.status_code == 200

    mismatched = client.post(
        "/orders/new",
        data=_payload(
            seed,
            product_id=[str(seed["product_id"]), str(seed["product_id"])],
            quantity=["1"],
        ),
    )
    assert mismatched.status_code == 200

    with app.app_context():
        assert Order.query.count() == before


@pytest.mark.parametrize("product_id", ["99999", "abc", "-1", "0", "1.5"])
def test_invalid_product_ids_are_rejected(app, client, seed, product_id):
    login(client, "employee@test.local")
    with app.app_context():
        before = Order.query.count()
    response = client.post(
        "/orders/new", data=_payload(seed, product_id=[product_id])
    )
    assert response.status_code == 200
    with app.app_context():
        assert Order.query.count() == before


@pytest.mark.parametrize("customer_id", ["99999", "abc", "", "-1"])
def test_invalid_customer_ids_are_rejected(app, client, seed, customer_id):
    login(client, "employee@test.local")
    with app.app_context():
        before = Order.query.count()
    response = client.post(
        "/orders/new", data=_payload(seed, customer_id=customer_id)
    )
    assert response.status_code == 200
    with app.app_context():
        assert Order.query.count() == before


@pytest.mark.parametrize(
    "field_name,field_value",
    [
        ("total_amount", "0.01"),
        ("subtotal", "0.01"),
        ("status", "APPROVED"),
        ("unit_price", "0.01"),
        ("line_total", "0.01"),
        ("product_name_snapshot", "Fake"),
        ("created_by_user_id", "1"),
        ("version", "99"),
    ],
)
def test_unexpected_form_fields_are_rejected(app, client, seed, field_name, field_value):
    login(client, "employee@test.local")
    with app.app_context():
        before = Order.query.count()
    response = client.post(
        "/orders/new", data=_payload(seed, **{field_name: field_value})
    )
    assert response.status_code == 200
    assert b"Unexpected form field" in response.data
    with app.app_context():
        assert Order.query.count() == before

    # Also rejected on edit.
    draft_id = seed["orders"]["draft_own"]
    edit = client.post(
        f"/orders/{draft_id}/edit",
        data=_payload(seed, **{field_name: field_value}),
    )
    assert edit.status_code == 200
    assert b"Unexpected form field" in edit.data
    with app.app_context():
        order = db.session.get(Order, draft_id)
        assert order.version == 1


def test_invalid_requested_date_is_rejected(app, client, seed):
    login(client, "employee@test.local")
    with app.app_context():
        before = Order.query.count()
    response = client.post(
        "/orders/new",
        data=_payload(seed, requested_delivery_date="not-a-date"),
    )
    assert response.status_code == 200
    assert b"valid date" in response.data
    with app.app_context():
        assert Order.query.count() == before


def test_text_length_limits_are_enforced(app, client, seed):
    login(client, "employee@test.local")
    with app.app_context():
        before = Order.query.count()

    long_reference = client.post(
        "/orders/new", data=_payload(seed, customer_reference="R" * 101)
    )
    assert long_reference.status_code == 200
    assert b"Customer reference must be 100 characters or fewer." in long_reference.data

    long_notes = client.post("/orders/new", data=_payload(seed, notes="N" * 2001))
    assert long_notes.status_code == 200
    assert b"Notes must be 2000 characters or fewer." in long_notes.data

    bad_currency = client.post("/orders/new", data=_payload(seed, currency="US"))
    assert bad_currency.status_code == 200

    with app.app_context():
        assert Order.query.count() == before


# ---------------------------------------------------------------------------
# Submission and authorization
# ---------------------------------------------------------------------------


def test_employee_can_create_and_submit_order(app, client, seed):
    _disable_extra_first_approver(app, seed)
    login(client, "employee@test.local")
    created = client.post(
        "/orders/new", data=_payload(seed, customer_reference="REF-SUBMIT")
    )
    assert created.status_code == 302
    with app.app_context():
        order = Order.query.order_by(Order.id.desc()).first()
        order_id = order.id
        assert order.status == "DRAFT"

    submitted = client.post(f"/orders/{order_id}/submit")
    assert submitted.status_code == 302
    assert submitted.headers["Location"].endswith(f"/orders/{order_id}")

    with app.app_context():
        db.session.expire_all()
        order = db.session.get(Order, order_id)
        assert order.status == "PENDING_FIRST_APPROVAL"
        assert order.version == 2
        assert order.submitted_at is not None
        assert len(order.stages) == 1
        stage = order.stages[0]
        assert stage.stage_code == "FIRST_APPROVAL"
        assert stage.status == "PENDING"
        assert stage.sequence_number == 1
        assert stage.order_version == order.version
        assert stage.department_id == seed["departments"]["MANAGEMENT"]
        assignment = ApprovalAssignment.query.filter_by(
            approval_stage_id=stage.id
        ).one()
        assert assignment.approver_user_id == seed["users"]["mgmt_lead"]
        assert assignment.assignment_status == "ACTIVE"

        audit = AuditLog.query.filter_by(action="ORDER_SUBMITTED").one()
        assert audit.actor_user_id == seed["users"]["employee"]
        assert audit.entity_id == str(order_id)
        after = json.loads(audit.after_json)
        assert after["status"] == "PENDING_FIRST_APPROVAL"
        assert after["stage_code"] == "FIRST_APPROVAL"
        assert after["assigned_approver_ids"] == [seed["users"]["mgmt_lead"]]

    detail = client.get(f"/orders/{order_id}")
    assert b"PENDING_FIRST_APPROVAL" in detail.data
    # No approval decision route exists in Phase 4.
    assert client.post(f"/orders/{order_id}/approve").status_code in (404, 405)


def test_unauthorized_users_cannot_submit_another_employees_draft(app, client, seed):
    draft_own_id = seed["orders"]["draft_own"]

    for email in (
        "employee2@test.local",
        "mgmt.lead@test.local",
        "admin@test.local",
    ):
        login(client, email)
        response = client.post(f"/orders/{draft_own_id}/submit")
        assert response.status_code == 302
        client.post("/logout")

    with app.app_context():
        order = db.session.get(Order, draft_own_id)
        assert order.status == "DRAFT"
        assert order.version == 1
        assert order.submitted_at is None
        assert order.stages == []
        assert AuditLog.query.filter_by(action="ORDER_SUBMITTED").count() == 0

        for actor_id in (
            seed["users"]["employee2"],
            seed["users"]["mgmt_lead"],
            seed["users"]["admin"],
        ):
            with pytest.raises(ValueError):
                OrderService.submit_order(
                    order_id=draft_own_id, actor_user_id=actor_id
                )
            db.session.rollback()


def test_multi_role_lead_with_employee_role_can_create_and_submit(app, client, seed):
    _disable_extra_first_approver(app, seed)
    lead_id = seed["users"]["mgmt_lead"]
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

    login(client, "mgmt.lead@test.local")
    assert client.get("/orders/new").status_code == 200
    created = client.post("/orders/new", data=_payload(seed))
    assert created.status_code == 302
    with app.app_context():
        order = Order.query.order_by(Order.id.desc()).first()
        order_id = order.id
        assert order.created_by_user_id == lead_id

    submitted = client.post(f"/orders/{order_id}/submit")
    assert submitted.status_code == 302
    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "PENDING_FIRST_APPROVAL"
        assert len(order.stages) == 1


def test_submission_fails_safely_without_an_active_first_approver(app, client, seed):
    lead_id = seed["users"]["mgmt_lead"]
    with app.app_context():
        lead = db.session.get(User, lead_id)
        lead.is_active = False
        other_assignment = UserRoleAssignment.query.filter_by(
            user_id=seed["users"]["other_dept_lead"],
            approval_scope="FIRST_APPROVAL",
        ).first()
        other_assignment.is_active = False
        db.session.commit()

    login(client, "employee@test.local")
    draft_id = seed["orders"]["draft_own"]
    response = client.post(
        f"/orders/{draft_id}/submit", follow_redirects=True
    )
    assert response.status_code == 200
    assert b"no active first-approval lead is assigned" in response.data

    with app.app_context():
        order = db.session.get(Order, draft_id)
        assert order.status == "DRAFT"
        assert order.version == 1
        assert order.submitted_at is None
        assert order.stages == []
        assert AuditLog.query.filter_by(action="ORDER_SUBMITTED").count() == 0


def test_submission_fails_safely_when_first_approver_department_is_inactive(app, client, seed):
    with app.app_context():
        department = db.session.get(Department, seed["departments"]["MANAGEMENT"])
        department.is_active = False
        other_assignment = UserRoleAssignment.query.filter_by(
            user_id=seed["users"]["other_dept_lead"],
            approval_scope="FIRST_APPROVAL",
        ).first()
        other_assignment.is_active = False
        db.session.commit()

    login(client, "employee@test.local")
    draft_id = seed["orders"]["draft_own"]
    response = client.post(f"/orders/{draft_id}/submit", follow_redirects=True)
    assert response.status_code == 200
    assert b"no active first-approval lead is assigned" in response.data
    with app.app_context():
        order = db.session.get(Order, draft_id)
        assert order.status == "DRAFT"
        assert order.stages == []


def test_submitted_order_cannot_be_edited(app, client, seed):
    _disable_extra_first_approver(app, seed)
    draft_id = seed["orders"]["draft_own"]
    login(client, "employee@test.local")
    assert client.post(f"/orders/{draft_id}/submit").status_code == 302

    with app.app_context():
        order = db.session.get(Order, draft_id)
        assert order.status == "PENDING_FIRST_APPROVAL"
        version_after_submit = order.version
        item_ids = sorted(item.id for item in order.items)

    edit_page = client.get(f"/orders/{draft_id}/edit")
    assert edit_page.status_code == 302
    assert edit_page.headers["Location"].endswith(f"/orders/{draft_id}")

    edit_post = client.post(
        f"/orders/{draft_id}/edit",
        data=_payload(seed, customer_reference="TAMPERED", notes="Tampered"),
    )
    assert edit_post.status_code == 302

    resubmit = client.post(f"/orders/{draft_id}/submit")
    assert resubmit.status_code == 302

    with app.app_context():
        db.session.expire_all()
        order = db.session.get(Order, draft_id)
        assert order.status == "PENDING_FIRST_APPROVAL"
        assert order.version == version_after_submit
        assert order.customer_reference is None
        assert order.notes is None
        assert sorted(item.id for item in order.items) == item_ids
        assert AuditLog.query.filter_by(action="ORDER_DRAFT_UPDATED").count() == 0
        assert AuditLog.query.filter_by(action="ORDER_SUBMITTED").count() == 1

        with pytest.raises(ValueError, match="Only DRAFT orders can be edited"):
            OrderService.update_draft_order(
                order_id=draft_id,
                actor_user_id=seed["users"]["employee"],
                customer_id=seed["customer_id"],
                items=[{"product_id": seed["product_id"], "quantity": "1"}],
            )
        db.session.rollback()


def test_failed_request_does_not_write_audit_entries(app, client, seed):
    login(client, "employee@test.local")
    with app.app_context():
        before = AuditLog.query.count()
    response = client.post("/orders/new", data=_payload(seed, quantity=["0"]))
    assert response.status_code == 200
    with app.app_context():
        assert AuditLog.query.count() == before


def test_order_service_rejects_non_employee_creation(app, seed):
    with app.app_context():
        for actor_id in (
            seed["users"]["mgmt_lead"],
            seed["users"]["packaging_lead"],
            seed["users"]["admin"],
        ):
            assert not AuthorizationService.can_create_order(actor_id)
            with pytest.raises(ValueError, match="Only employees can create orders"):
                OrderService.create_draft_order(
                    customer_id=seed["customer_id"],
                    created_by_user_id=actor_id,
                    items=[{"product_id": seed["product_id"], "quantity": "1"}],
                )
            db.session.rollback()
        assert Order.query.count() == 4
