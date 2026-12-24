import json

import pytest

from app.extensions import db
from app.models import (
    ApprovalAssignment,
    ApprovalDecision,
    ApprovalStage,
    AuditLog,
    Order,
    Role,
    User,
    UserRoleAssignment,
)
from app.services.authorization_service import AuthorizationService
from app.services.order_service import OrderService
from app.services.workflow_service import WorkflowService


def _add_packaging_stage(app, order_id, packaging_lead_id, department_id):
    with app.app_context():
        order = db.session.get(Order, order_id)
        stage = ApprovalStage(
            order_id=order.id,
            stage_code=WorkflowService.PACKAGING_STAGE,
            department_id=department_id,
            status="PENDING",
            sequence_number=2,
            order_version=order.version,
        )
        db.session.add(stage)
        db.session.flush()
        assignment = ApprovalAssignment(
            approval_stage_id=stage.id,
            approver_user_id=packaging_lead_id,
            assignment_status="ACTIVE",
        )
        db.session.add(assignment)
        db.session.commit()
        return stage.id


def _state(app, order_id, stage_id):
    with app.app_context():
        order = db.session.get(Order, order_id)
        stage = db.session.get(ApprovalStage, stage_id)
        decision_count = ApprovalDecision.query.filter_by(
            approval_stage_id=stage_id
        ).count()
        audit_count = AuditLog.query.count()
        return {
            "order_status": order.status,
            "order_version": order.version,
            "stage_status": stage.status,
            "stage_decided_at": stage.decided_at,
            "decision_count": decision_count,
            "audit_count": audit_count,
        }


# ---------------------------------------------------------------------------
# State-transition table
# ---------------------------------------------------------------------------


def test_order_transition_map_matches_documented_states():
    allowed = {
        ("DRAFT", "PENDING_FIRST_APPROVAL"),
        ("DRAFT", "CANCELLED"),
        ("PENDING_FIRST_APPROVAL", "PENDING_PACKAGING_APPROVAL"),
        ("PENDING_FIRST_APPROVAL", "REJECTED"),
        ("PENDING_FIRST_APPROVAL", "CANCELLED"),
        ("PENDING_PACKAGING_APPROVAL", "READY_FOR_FULFILMENT"),
        ("PENDING_PACKAGING_APPROVAL", "REJECTED"),
        ("PENDING_PACKAGING_APPROVAL", "CANCELLED"),
        ("READY_FOR_FULFILMENT", "PACKING"),
        ("READY_FOR_FULFILMENT", "SHIPPED"),
        ("PACKING", "PACKED"),
        ("PACKED", "SHIPPED"),
    }
    statuses = (
        "DRAFT",
        "PENDING_FIRST_APPROVAL",
        "PENDING_PACKAGING_APPROVAL",
        "READY_FOR_FULFILMENT",
        "PACKING",
        "PACKED",
        "SHIPPED",
        "REJECTED",
        "CANCELLED",
    )
    for current in statuses:
        for target in statuses:
            assert WorkflowService.can_transition(current, target) is (
                (current, target) in allowed
            ), (current, target)

    for terminal in ("SHIPPED", "REJECTED", "CANCELLED"):
        for target in statuses:
            assert not WorkflowService.can_transition(terminal, target)

    with pytest.raises(ValueError, match="Invalid order status transition"):
        WorkflowService.assert_transition("DRAFT", "READY_FOR_FULFILMENT")
    with pytest.raises(ValueError, match="Invalid order status transition"):
        WorkflowService.assert_transition("REJECTED", "PENDING_FIRST_APPROVAL")


# ---------------------------------------------------------------------------
# Permitted approvals
# ---------------------------------------------------------------------------


def test_designated_lead_approves_first_stage_and_order_moves_to_packaging(
    app, seed
):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]
    lead_id = seed["users"]["mgmt_lead"]

    with app.app_context():
        decision = WorkflowService.decide_stage(
            stage_id=stage_id,
            actor_user_id=lead_id,
            action="APPROVE",
            channel="PORTAL",
            request_id="req-approve-1",
            ip_address="127.0.0.1",
        )
        assert decision.action == "APPROVED"
        decision_id = decision.id

        db.session.expire_all()
        order = db.session.get(Order, order_id)
        stage = db.session.get(ApprovalStage, stage_id)
        assert order.status == "PENDING_PACKAGING_APPROVAL"
        assert order.version == 2  # Decisions do not change the order content.
        assert stage.status == "APPROVED"
        assert stage.decided_at is not None
        assert len(order.stages) == 1  # Packaging-stage creation is Phase 8.

        stored = db.session.get(ApprovalDecision, decision_id)
        assert stored.approval_stage_id == stage_id
        assert stored.actor_user_id == lead_id
        assert stored.action == "APPROVED"
        assert stored.reason_category is None
        assert stored.reason_explanation is None
        assert stored.channel == "PORTAL"
        assert stored.order_version == 2
        assert stored.decided_at is not None
        assert stored.token_id is None

        stage_audit = AuditLog.query.filter_by(
            action="APPROVAL_STAGE_APPROVED", entity_type="approval_stage"
        ).one()
        assert stage_audit.actor_user_id == lead_id
        assert stage_audit.entity_id == str(stage_id)
        assert stage_audit.channel == "PORTAL"
        assert stage_audit.request_id == "req-approve-1"
        assert stage_audit.ip_address == "127.0.0.1"
        after = json.loads(stage_audit.after_json)
        assert after["order_id"] == order_id
        assert after["stage_code"] == "FIRST_APPROVAL"
        assert after["status"] == "APPROVED"
        assert after["action"] == "APPROVED"
        assert after["decision_id"] == decision_id
        assert after["reason_category"] is None
        assert after["reason_explanation"] is None
        assert "token" not in stage_audit.after_json.lower()

        order_audit = AuditLog.query.filter_by(
            action="ORDER_STATUS_CHANGED", entity_type="order"
        ).one()
        assert order_audit.actor_user_id == lead_id
        assert order_audit.entity_id == str(order_id)
        assert json.loads(order_audit.before_json)["status"] == (
            "PENDING_FIRST_APPROVAL"
        )
        assert json.loads(order_audit.after_json)["status"] == (
            "PENDING_PACKAGING_APPROVAL"
        )

        assert not AuthorizationService.can_decide_stage(lead_id, stage_id)
        assert AuthorizationService.can_view_order(lead_id, order_id) is False


def test_packaging_stage_approval_moves_order_to_ready_for_fulfilment(app, seed):
    order_id = seed["orders"]["pending_packaging"]
    stage_id = seed["stages"]["packaging"]
    lead_id = seed["users"]["packaging_lead"]

    with app.app_context():
        decision = WorkflowService.decide_stage(
            stage_id=stage_id,
            actor_user_id=lead_id,
            action="APPROVED",
        )
        assert decision.action == "APPROVED"
        assert decision.channel == "PORTAL"

        db.session.expire_all()
        order = db.session.get(Order, order_id)
        stage = db.session.get(ApprovalStage, stage_id)
        assert order.status == "READY_FOR_FULFILMENT"
        assert order.version == 3
        assert stage.status == "APPROVED"
        assert stage.decided_at is not None

        audit = AuditLog.query.filter_by(
            action="APPROVAL_STAGE_APPROVED", entity_type="approval_stage"
        ).one()
        after = json.loads(audit.after_json)
        assert after["stage_code"] == "PACKAGING_APPROVAL"
        assert after["order_id"] == order_id


# ---------------------------------------------------------------------------
# Rejection reasons
# ---------------------------------------------------------------------------


def test_rejection_with_predefined_reason_updates_order_stage_and_audit(
    app, seed
):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]
    lead_id = seed["users"]["mgmt_lead"]

    with app.app_context():
        decision = WorkflowService.decide_stage(
            stage_id=stage_id,
            actor_user_id=lead_id,
            action="REJECT",
            rejection_category="INCORRECT_INFORMATION",
            channel="PORTAL",
        )
        assert decision.action == "REJECTED"
        assert decision.reason_category == "INCORRECT_INFORMATION"
        assert decision.reason_explanation is None

        db.session.expire_all()
        order = db.session.get(Order, order_id)
        stage = db.session.get(ApprovalStage, stage_id)
        assert order.status == "REJECTED"
        assert stage.status == "REJECTED"
        assert stage.decided_at is not None

        audit = AuditLog.query.filter_by(
            action="APPROVAL_STAGE_REJECTED", entity_type="approval_stage"
        ).one()
        after = json.loads(audit.after_json)
        assert after["action"] == "REJECTED"
        assert after["reason_category"] == "INCORRECT_INFORMATION"
        assert after["reason_explanation"] is None
        assert after["order_id"] == order_id
        assert after["stage_code"] == "FIRST_APPROVAL"


def test_rejection_with_other_records_category_and_explanation_separately(
    app, seed
):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]

    with app.app_context():
        decision = WorkflowService.decide_stage(
            stage_id=stage_id,
            actor_user_id=seed["users"]["mgmt_lead"],
            action="REJECT",
            rejection_category="OTHER",
            rejection_explanation="  Customer must confirm the delivery address.  ",
        )
        db.session.expire_all()
        stored = db.session.get(ApprovalDecision, decision.id)
        assert stored.reason_category == "OTHER"
        assert stored.reason_explanation == (
            "Customer must confirm the delivery address."
        )
        assert db.session.get(Order, order_id).status == "REJECTED"
        assert db.session.get(ApprovalStage, stage_id).status == "REJECTED"


@pytest.mark.parametrize("explanation", [None, "", "   ", "\t\n"])
def test_rejection_with_other_requires_non_empty_explanation(
    app, seed, explanation
):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]
    before = _state(app, order_id, stage_id)

    with app.app_context():
        with pytest.raises(ValueError, match="Enter an explanation"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=seed["users"]["mgmt_lead"],
                action="REJECT",
                rejection_category="OTHER",
                rejection_explanation=explanation,
            )

    assert _state(app, order_id, stage_id) == before


@pytest.mark.parametrize("category", [None, "", "   ", "UNKNOWN_CATEGORY"])
def test_rejection_without_valid_reason_is_rejected(app, seed, category):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]
    before = _state(app, order_id, stage_id)

    with app.app_context():
        with pytest.raises(ValueError):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=seed["users"]["mgmt_lead"],
                action="REJECT",
                rejection_category=category,
            )

    assert _state(app, order_id, stage_id) == before


def test_rejection_reason_options_are_configurable(app, seed):
    app.config["REJECTION_REASON_OPTIONS"] = {
        "CUSTOM_REASON": "Custom reason",
        "OTHER": "Other",
    }
    app.config["REJECTION_REASON_OTHER_CODE"] = "OTHER"

    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]
    with app.app_context():
        decision = WorkflowService.decide_stage(
            stage_id=stage_id,
            actor_user_id=seed["users"]["mgmt_lead"],
            action="REJECT",
            rejection_category="CUSTOM_REASON",
            rejection_explanation="Optional detail",
        )
        assert decision.reason_category == "CUSTOM_REASON"
        assert decision.reason_explanation == "Optional detail"

    # A category that is only in the default DEMO configuration is no longer
    # accepted when configuration replaces it.
    with app.app_context():
        order = db.session.get(Order, order_id)
        # The fixture order is now rejected, so use a fresh pending order/stage.
        assert order.status == "REJECTED"

    with app.app_context():
        assert (
            "INCORRECT_INFORMATION"
            not in WorkflowService.rejection_reason_options()
        )


# ---------------------------------------------------------------------------
# Stage decisions cannot be repeated
# ---------------------------------------------------------------------------


def test_stage_cannot_be_decided_more_than_once(app, seed):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]
    lead_id = seed["users"]["mgmt_lead"]

    with app.app_context():
        first_decision = WorkflowService.decide_stage(
            stage_id=stage_id,
            actor_user_id=lead_id,
            action="APPROVE",
        )
        first_decision_id = first_decision.id
        decisions_after_first = ApprovalDecision.query.count()
        audits_after_first = AuditLog.query.count()
        state_after_first = _state(app, order_id, stage_id)

        with pytest.raises(ValueError, match="cannot be decided again"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=lead_id,
                action="REJECT",
                rejection_category="MISSING_INFORMATION",
            )

    assert _state(app, order_id, stage_id) == state_after_first
    with app.app_context():
        assert ApprovalDecision.query.count() == decisions_after_first == 1
        assert AuditLog.query.count() == audits_after_first
        stored = db.session.get(ApprovalDecision, first_decision_id)
        assert stored.action == "APPROVED"
        assert db.session.get(Order, order_id).status == "PENDING_PACKAGING_APPROVAL"
        assert db.session.get(ApprovalStage, stage_id).status == "APPROVED"


# ---------------------------------------------------------------------------
# Authorization and stage-skipping protections
# ---------------------------------------------------------------------------


def test_unassigned_lead_is_denied_without_database_changes(app, seed):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]

    with app.app_context():
        unassigned = User(
            full_name="Unassigned Lead",
            email="unassigned.lead@test.local",
            password_hash="placeholder",
            is_active=True,
        )
        db.session.add(unassigned)
        db.session.flush()
        role = Role.query.filter_by(name="LEAD").one()
        db.session.add(
            UserRoleAssignment(
                user_id=unassigned.id,
                role_id=role.id,
                department_id=seed["departments"]["MANAGEMENT"],
                approval_scope="FIRST_APPROVAL",
                is_active=True,
            )
        )
        db.session.commit()
        unassigned_id = unassigned.id

    before = _state(app, order_id, stage_id)
    with app.app_context():
        assert not AuthorizationService.can_decide_stage(unassigned_id, stage_id)
        with pytest.raises(ValueError, match="not the designated approver"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=unassigned_id,
                action="APPROVE",
            )
    assert _state(app, order_id, stage_id) == before


def test_leads_assigned_to_other_stage_or_scope_are_denied(app, seed):
    first_order_id = seed["orders"]["pending_first"]
    first_stage_id = seed["stages"]["first"]
    packaging_order_id = seed["orders"]["pending_packaging"]
    packaging_stage_id = seed["stages"]["packaging"]

    first_before = _state(app, first_order_id, first_stage_id)
    packaging_before = _state(app, packaging_order_id, packaging_stage_id)

    with app.app_context():
        for actor_key in ("packaging_lead", "other_dept_lead", "employee", "admin"):
            with pytest.raises(ValueError, match="not the designated approver"):
                WorkflowService.decide_stage(
                    stage_id=first_stage_id,
                    actor_user_id=seed["users"][actor_key],
                    action="APPROVE",
                )
        with pytest.raises(ValueError, match="not the designated approver"):
            WorkflowService.decide_stage(
                stage_id=packaging_stage_id,
                actor_user_id=seed["users"]["mgmt_lead"],
                action="APPROVE",
            )

    assert _state(app, first_order_id, first_stage_id) == first_before
    assert _state(app, packaging_order_id, packaging_stage_id) == packaging_before


def test_inactive_stage_assignment_denies_decision_without_changes(app, seed):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]

    with app.app_context():
        assignment = db.session.get(
            ApprovalAssignment, seed["assignment_ids"]["mgmt_first"]
        )
        assignment.assignment_status = "SUPERSEDED"
        db.session.commit()

    before = _state(app, order_id, stage_id)
    with app.app_context():
        with pytest.raises(ValueError, match="not the designated approver"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=seed["users"]["mgmt_lead"],
                action="APPROVE",
            )
    assert _state(app, order_id, stage_id) == before


def test_packaging_stage_cannot_skip_first_approval_stage(app, seed):
    order_id = seed["orders"]["pending_first"]
    lead_id = seed["users"]["packaging_lead"]
    packaging_stage_id = _add_packaging_stage(
        app, order_id, lead_id, seed["departments"]["PACKAGING"]
    )
    before = _state(app, order_id, packaging_stage_id)

    with app.app_context():
        assert not AuthorizationService.can_decide_stage(
            lead_id, packaging_stage_id
        )
        with pytest.raises(ValueError, match="does not match pending stage"):
            WorkflowService.decide_stage(
                stage_id=packaging_stage_id,
                actor_user_id=lead_id,
                action="APPROVE",
            )

    assert _state(app, order_id, packaging_stage_id) == before


@pytest.mark.parametrize("terminal_status", ["REJECTED", "CANCELLED"])
def test_rejected_or_cancelled_order_cannot_advance(app, seed, terminal_status):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]

    with app.app_context():
        order = db.session.get(Order, order_id)
        order.status = terminal_status
        db.session.commit()

    before = _state(app, order_id, stage_id)
    with app.app_context():
        with pytest.raises(ValueError, match="cannot advance"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=seed["users"]["mgmt_lead"],
                action="APPROVE",
            )
    assert _state(app, order_id, stage_id) == before


def test_wrong_order_version_blocks_decision_without_changes(app, seed):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]

    with app.app_context():
        order = db.session.get(Order, order_id)
        order.version = order.version + 1
        db.session.commit()

    before = _state(app, order_id, stage_id)
    with app.app_context():
        with pytest.raises(ValueError, match="version"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=seed["users"]["mgmt_lead"],
                action="APPROVE",
            )
        with pytest.raises(ValueError, match="version"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=seed["users"]["mgmt_lead"],
                action="REJECT",
                rejection_category="MISSING_INFORMATION",
            )
    assert _state(app, order_id, stage_id) == before


def test_invalid_action_and_channel_are_rejected_without_changes(app, seed):
    order_id = seed["orders"]["pending_first"]
    stage_id = seed["stages"]["first"]
    lead_id = seed["users"]["mgmt_lead"]
    before = _state(app, order_id, stage_id)

    with app.app_context():
        with pytest.raises(ValueError, match="Decision action"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=lead_id,
                action="FORCE_APPROVE",
            )
        with pytest.raises(ValueError, match="Decision channel"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=lead_id,
                action="APPROVE",
                channel="BROWSER",
            )
        with pytest.raises(ValueError, match="only allowed for a rejection"):
            WorkflowService.decide_stage(
                stage_id=stage_id,
                actor_user_id=lead_id,
                action="APPROVE",
                rejection_category="OTHER",
                rejection_explanation="Not a rejection",
            )

    assert _state(app, order_id, stage_id) == before


# ---------------------------------------------------------------------------
# History across sequential stages
# ---------------------------------------------------------------------------


def test_approval_and_later_rejection_preserve_earlier_decision_and_history(
    app, seed
):
    order_id = seed["orders"]["pending_first"]
    first_stage_id = seed["stages"]["first"]

    with app.app_context():
        first_decision = WorkflowService.decide_stage(
            stage_id=first_stage_id,
            actor_user_id=seed["users"]["mgmt_lead"],
            action="APPROVE",
        )
        packaging_stage_id = _add_packaging_stage(
            app,
            order_id,
            seed["users"]["packaging_lead"],
            seed["departments"]["PACKAGING"],
        )
        second_decision = WorkflowService.decide_stage(
            stage_id=packaging_stage_id,
            actor_user_id=seed["users"]["packaging_lead"],
            action="REJECT",
            rejection_category="REQUIRES_CLARIFICATION",
            rejection_explanation="Packaging size is not confirmed.",
        )

        db.session.expire_all()
        order = db.session.get(Order, order_id)
        assert order.status == "REJECTED"
        first_stage = db.session.get(ApprovalStage, first_stage_id)
        packaging_stage = db.session.get(ApprovalStage, packaging_stage_id)
        assert first_stage.status == "APPROVED"
        assert packaging_stage.status == "REJECTED"

        decisions = (
            ApprovalDecision.query.filter_by(approval_stage_id=first_stage_id)
            .all()
        )
        assert len(decisions) == 1
        assert decisions[0].id == first_decision.id
        assert decisions[0].action == "APPROVED"
        assert decisions[0].reason_category is None

        rejected = (
            ApprovalDecision.query.filter_by(
                approval_stage_id=packaging_stage_id
            )
            .all()
        )
        assert len(rejected) == 1
        assert rejected[0].id == second_decision.id
        assert rejected[0].action == "REJECTED"
        assert rejected[0].reason_category == "REQUIRES_CLARIFICATION"
        assert rejected[0].reason_explanation == (
            "Packaging size is not confirmed."
        )

        assert (
            AuditLog.query.filter_by(action="APPROVAL_STAGE_APPROVED").count()
            == 1
        )
        assert (
            AuditLog.query.filter_by(action="APPROVAL_STAGE_REJECTED").count()
            == 1
        )
        status_changes = (
            AuditLog.query.filter_by(
                action="ORDER_STATUS_CHANGED", entity_type="order"
            )
            .order_by(AuditLog.id)
            .all()
        )
        assert len(status_changes) == 2
        transitions = [
            (
                json.loads(log.before_json)["status"],
                json.loads(log.after_json)["status"],
            )
            for log in status_changes
        ]
        assert transitions == [
            ("PENDING_FIRST_APPROVAL", "PENDING_PACKAGING_APPROVAL"),
            ("PENDING_PACKAGING_APPROVAL", "REJECTED"),
        ]


# ---------------------------------------------------------------------------
# Configurable first-approval routing
# ---------------------------------------------------------------------------


def test_submission_routes_to_the_sole_configured_first_approver(app, seed):
    with app.app_context():
        mgmt_assignment = UserRoleAssignment.query.filter_by(
            user_id=seed["users"]["mgmt_lead"],
            approval_scope="FIRST_APPROVAL",
        ).one()
        mgmt_assignment.is_active = False
        db.session.commit()

        order = OrderService.submit_order(
            order_id=seed["orders"]["draft_own"],
            actor_user_id=seed["users"]["employee"],
        )
        assert order.status == "PENDING_FIRST_APPROVAL"
        stage = order.stages[0]
        assert stage.stage_code == "FIRST_APPROVAL"
        assert stage.department_id == seed["departments"]["OPERATIONS"]
        assignments = ApprovalAssignment.query.filter_by(
            approval_stage_id=stage.id
        ).all()
        assert len(assignments) == 1
        assert assignments[0].approver_user_id == seed["users"]["other_dept_lead"]
        assert assignments[0].assignment_status == "ACTIVE"


def test_submission_fails_safely_when_multiple_first_approvers_are_configured(
    app, seed
):
    order_id = seed["orders"]["draft_own"]
    before = _state(app, order_id, seed["stages"]["first"])

    with app.app_context():
        with pytest.raises(
            ValueError, match="more than one active first-approval lead"
        ):
            OrderService.submit_order(
                order_id=order_id,
                actor_user_id=seed["users"]["employee"],
            )

    after = _state(app, order_id, seed["stages"]["first"])
    assert after == before
    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "DRAFT"
        assert order.version == 1
        assert order.stages == []
        assert AuditLog.query.filter_by(action="ORDER_SUBMITTED").count() == 0

    # A second active first-approval lead in the same department is also
    # ambiguous and must fail instead of assigning both or guessing.
    with app.app_context():
        other_assignment = UserRoleAssignment.query.filter_by(
            user_id=seed["users"]["other_dept_lead"],
            approval_scope="FIRST_APPROVAL",
        ).one()
        other_assignment.is_active = False
        second_lead = User(
            full_name="Second Management Lead",
            email="second.mgmt.lead@test.local",
            password_hash="placeholder",
            is_active=True,
        )
        db.session.add(second_lead)
        db.session.flush()
        role_id = Role.query.filter_by(name="LEAD").one().id
        db.session.add(
            UserRoleAssignment(
                user_id=second_lead.id,
                role_id=role_id,
                department_id=seed["departments"]["MANAGEMENT"],
                approval_scope="FIRST_APPROVAL",
                is_active=True,
            )
        )
        db.session.commit()

        with pytest.raises(
            ValueError, match="more than one active first-approval lead"
        ):
            OrderService.submit_order(
                order_id=order_id,
                actor_user_id=seed["users"]["employee"],
            )

    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "DRAFT"
        assert order.stages == []
        assert AuditLog.query.filter_by(action="ORDER_SUBMITTED").count() == 0
