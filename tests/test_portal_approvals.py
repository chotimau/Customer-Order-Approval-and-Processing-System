import json

import pytest

from app.extensions import db
from app.models import ApprovalDecision, AuditLog, Order
from app.services.authorization_service import AuthorizationService
from app.services.workflow_service import WorkflowService


def _decide_url(seed, order_key="pending_first", stage_key="first"):
    return (
        f"/orders/{seed['orders'][order_key]}"
        f"/approvals/{seed['stages'][stage_key]}/decide"
    )


def _state(app, order_id, stage_id):
    with app.app_context():
        order = db.session.get(Order, order_id)
        stage = db.session.get(__import__("app.models", fromlist=["ApprovalStage"]).ApprovalStage, stage_id)
        return {
            "order_status": order.status,
            "order_version": order.version,
            "stage_status": stage.status,
            "decision_count": __import__("app.models", fromlist=["ApprovalDecision"]).ApprovalDecision.query.filter_by(
                approval_stage_id=stage_id
            ).count(),
            "audit_count": AuditLog.query.count(),
        }


@pytest.fixture
def mgmt_login(client, seed):
    from tests.conftest import login

    login(client, "mgmt.lead@test.local")
    return seed


def test_assigned_lead_can_view_queue_and_order(mgmt_login, client, seed):
    response = client.get("/approvals")
    assert response.status_code == 200
    assert b"ORD-TEST-0003" in response.data

    response = client.get(f"/orders/{seed['orders']['pending_first']}")
    assert response.status_code == 200
    assert b"Approve" in response.data
    assert b"Reject" in response.data


def test_approval_queue_is_limited_to_assigned_lead(seed, client):
    from tests.conftest import login

    login(client, "packaging.lead@test.local")
    response = client.get("/approvals")
    assert response.status_code == 200
    assert b"ORD-TEST-0004" in response.data
    assert b"ORD-TEST-0003" not in response.data


def test_employee_cannot_use_approval_queue_or_decide(seed, client):
    from tests.conftest import login

    login(client, "employee@test.local")
    assert client.get("/approvals").status_code == 403
    response = client.post(
        _decide_url(seed),
        data={"action": "APPROVE"},
    )
    assert response.status_code == 403


def test_unassigned_lead_cannot_view_or_decide_pending_stage(seed, client, app):
    from tests.conftest import login

    login(client, "operations.lead@test.local")
    response = client.get(f"/orders/{seed['orders']['pending_first']}")
    assert response.status_code == 302

    before = _state(app, seed["orders"]["pending_first"], seed["stages"]["first"])
    response = client.post(
        _decide_url(seed),
        data={"action": "APPROVE"},
    )
    assert response.status_code in (302, 403)
    assert _state(app, seed["orders"]["pending_first"], seed["stages"]["first"]) == before


def test_inactive_lead_cannot_log_in(client):
    from tests.conftest import login

    response = login(client, "inactive.lead@test.local")
    assert response.status_code in (401, 302)


def test_revoked_assignment_denies_decision(seed, client, app):
    from tests.conftest import login

    with app.app_context():
        from app.models import ApprovalAssignment

        assignment = db.session.get(
            ApprovalAssignment, seed["assignment_ids"]["mgmt_first"]
        )
        assignment.assignment_status = "SUPERSEDED"
        db.session.commit()

    login(client, "mgmt.lead@test.local")
    before = _state(app, seed["orders"]["pending_first"], seed["stages"]["first"])
    response = client.post(
        _decide_url(seed),
        data={"action": "APPROVE"},
    )
    assert response.status_code == 302
    assert _state(app, seed["orders"]["pending_first"], seed["stages"]["first"]) == before


def test_assigned_lead_can_approve_pending_stage(seed, client, app):
    from tests.conftest import login

    login(client, "mgmt.lead@test.local")
    before_audits = None
    with app.app_context():
        before_audits = AuditLog.query.count()

    response = client.post(
        _decide_url(seed),
        data={"action": "APPROVE"},
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        order = db.session.get(Order, seed["orders"]["pending_first"])
        stage_id = seed["stages"]["first"]
        from app.models import ApprovalStage

        stage = db.session.get(ApprovalStage, stage_id)
        assert order.status == "PENDING_PACKAGING_APPROVAL"
        assert order.version == 2
        assert stage.status == "APPROVED"
        assert stage.decided_at is not None
        decisions = ApprovalDecision.query.filter_by(approval_stage_id=stage_id).all()
        assert len(decisions) == 1
        assert decisions[0].action == "APPROVED"
        assert decisions[0].channel == "PORTAL"
        assert AuditLog.query.count() == before_audits + 2


def test_already_decided_stage_cannot_be_decided_again(seed, client, app):
    from tests.conftest import login

    login(client, "mgmt.lead@test.local")
    first = client.post(_decide_url(seed), data={"action": "APPROVE"})
    assert first.status_code in (200, 302)

    before = _state(app, seed["orders"]["pending_first"], seed["stages"]["first"])
    response = client.post(
        _decide_url(seed),
        data={"action": "REJECT", "rejection_category": "MISSING_INFORMATION"},
    )
    assert response.status_code in (200, 302)
    assert _state(app, seed["orders"]["pending_first"], seed["stages"]["first"]) == before


def test_stale_order_version_is_rejected(seed, client, app):
    from tests.conftest import login

    with app.app_context():
        order = db.session.get(Order, seed["orders"]["pending_first"])
        order.version = order.version + 1
        db.session.commit()

    login(client, "mgmt.lead@test.local")
    before = _state(app, seed["orders"]["pending_first"], seed["stages"]["first"])
    response = client.post(
        _decide_url(seed),
        data={"action": "APPROVE"},
    )
    assert response.status_code in (200, 302)
    assert _state(app, seed["orders"]["pending_first"], seed["stages"]["first"]) == before


def test_rejection_without_reason_is_rejected(seed, client, app):
    from tests.conftest import login

    login(client, "mgmt.lead@test.local")
    before = _state(app, seed["orders"]["pending_first"], seed["stages"]["first"])
    response = client.post(
        _decide_url(seed),
        data={"action": "REJECT"},
    )
    assert response.status_code in (200, 302)
    assert _state(app, seed["orders"]["pending_first"], seed["stages"]["first"]) == before


def test_other_without_explanation_is_rejected(seed, client, app):
    from tests.conftest import login

    login(client, "mgmt.lead@test.local")
    before = _state(app, seed["orders"]["pending_first"], seed["stages"]["first"])
    response = client.post(
        _decide_url(seed),
        data={"action": "REJECT", "rejection_category": "OTHER"},
    )
    assert response.status_code in (200, 302)
    assert _state(app, seed["orders"]["pending_first"], seed["stages"]["first"]) == before


def test_valid_rejection_records_category_and_explanation(seed, client, app):
    from tests.conftest import login

    login(client, "mgmt.lead@test.local")
    response = client.post(
        _decide_url(seed),
        data={
            "action": "REJECT",
            "rejection_category": "OTHER",
            "rejection_explanation": "  Customer must confirm the address.  ",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        order = db.session.get(Order, seed["orders"]["pending_first"])
        stage_id = seed["stages"]["first"]
        assert order.status == "REJECTED"
        decision = ApprovalDecision.query.filter_by(approval_stage_id=stage_id).one()
        assert decision.action == "REJECTED"
        assert decision.reason_category == "OTHER"
        assert decision.reason_explanation == "Customer must confirm the address."
        assert decision.channel == "PORTAL"


def test_lead_from_other_scope_is_denied(seed, client, app):
    from tests.conftest import login

    login(client, "packaging.lead@test.local")
    before = _state(app, seed["orders"]["pending_first"], seed["stages"]["first"])
    response = client.post(
        _decide_url(seed),
        data={"action": "APPROVE"},
    )
    assert response.status_code in (302, 403)
    assert _state(app, seed["orders"]["pending_first"], seed["stages"]["first"]) == before


def test_packaging_lead_can_approve_packaging_stage(seed, client, app):
    from tests.conftest import login

    login(client, "packaging.lead@test.local")
    response = client.post(
        _decide_url(seed, "pending_packaging", "packaging"),
        data={"action": "APPROVE"},
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        order = db.session.get(Order, seed["orders"]["pending_packaging"])
        assert order.status == "READY_FOR_FULFILMENT"


def test_path_order_stage_mismatch_is_rejected(seed, client, app):
    from tests.conftest import login

    login(client, "mgmt.lead@test.local")
    mismatched_url = f"/orders/{seed['orders']['pending_packaging']}/approvals/{seed['stages']['first']}/decide"
    before = _state(app, seed["orders"]["pending_first"], seed["stages"]["first"])
    response = client.post(mismatched_url, data={"action": "APPROVE"})
    assert response.status_code in (302, 404)
    assert _state(app, seed["orders"]["pending_first"], seed["stages"]["first"]) == before
