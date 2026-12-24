import json
from datetime import datetime, timezone

from flask import current_app
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import ApprovalDecision, ApprovalStage, ApprovalToken, AuditLog, Order

ORDER_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"PENDING_FIRST_APPROVAL", "CANCELLED"},
    "PENDING_FIRST_APPROVAL": {"PENDING_PACKAGING_APPROVAL", "REJECTED", "CANCELLED"},
    "PENDING_PACKAGING_APPROVAL": {"READY_FOR_FULFILMENT", "REJECTED", "CANCELLED"},
    "READY_FOR_FULFILMENT": {"PACKING", "SHIPPED"},
    "PACKING": {"PACKED"},
    "PACKED": {"SHIPPED"},
    "SHIPPED": set(),
    "REJECTED": set(),
    "CANCELLED": set(),
}

DEFAULT_REJECTION_REASON_OPTIONS: dict[str, str] = {
    "INCORRECT_INFORMATION": "Incorrect information",
    "MISSING_INFORMATION": "Missing information",
    "REQUIRES_CLARIFICATION": "Requires clarification",
    "OTHER": "Other",
}

ALLOWED_DECISION_CHANNELS = ("PORTAL", "EMAIL_LINK")

ACTION_ALIASES = {
    "APPROVE": "APPROVED",
    "APPROVED": "APPROVED",
    "REJECT": "REJECTED",
    "REJECTED": "REJECTED",
}


class WorkflowService:
    FIRST_STAGE = "FIRST_APPROVAL"
    PACKAGING_STAGE = "PACKAGING_APPROVAL"
    STAGE_APPROVAL_STATUS = {
        FIRST_STAGE: "PENDING_PACKAGING_APPROVAL",
        PACKAGING_STAGE: "READY_FOR_FULFILMENT",
    }
    STAGE_PENDING_ORDER_STATUS = {
        FIRST_STAGE: "PENDING_FIRST_APPROVAL",
        PACKAGING_STAGE: "PENDING_PACKAGING_APPROVAL",
    }
    STAGE_SEQUENCE = {
        FIRST_STAGE: 1,
        PACKAGING_STAGE: 2,
    }
    MAX_REASON_EXPLANATION_LENGTH = 2000
    TERMINAL_ORDER_STATUSES = ("SHIPPED", "REJECTED", "CANCELLED")

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @staticmethod
    def can_transition(current_status: str, next_status: str) -> bool:
        return next_status in ORDER_TRANSITIONS.get(current_status, set())

    @classmethod
    def assert_transition(cls, current_status: str, next_status: str) -> None:
        if not cls.can_transition(current_status, next_status):
            raise ValueError(
                f"Invalid order status transition: {current_status} -> {next_status}."
            )

    @classmethod
    def pending_status_for_stage(cls, stage_code: str) -> str | None:
        return cls.STAGE_PENDING_ORDER_STATUS.get((stage_code or "").upper())

    @classmethod
    def approved_order_status(cls, stage_code: str) -> str | None:
        return cls.STAGE_APPROVAL_STATUS.get((stage_code or "").upper())

    @classmethod
    def rejection_reason_options(cls) -> dict[str, str]:
        configured = current_app.config.get("REJECTION_REASON_OPTIONS")
        if isinstance(configured, dict) and configured:
            return {str(code): str(label) for code, label in configured.items()}
        return dict(DEFAULT_REJECTION_REASON_OPTIONS)

    @classmethod
    def other_rejection_code(cls) -> str:
        return str(
            current_app.config.get(
                "REJECTION_REASON_OTHER_CODE", "OTHER"
            )
        )

    @staticmethod
    def _clean_optional_text(value) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @classmethod
    def validate_rejection_reason(
        cls,
        *,
        action: str,
        rejection_category=None,
        rejection_explanation=None,
    ) -> tuple[str | None, str | None]:
        """Validate and normalize a decision reason.

        Rejection categories come from configuration. A rejection must select
        one configured category. The configured "other" category also requires
        a non-empty explanation. No default reason is ever substituted.
        """
        category = cls._clean_optional_text(rejection_category)
        explanation = cls._clean_optional_text(rejection_explanation)

        if action == "APPROVED":
            if category is not None or explanation is not None:
                raise ValueError("A rejection reason is only allowed for a rejection.")
            return None, None

        if action != "REJECTED":
            raise ValueError("Decision action must be APPROVE or REJECT.")

        if category is None:
            raise ValueError("Select a rejection reason.")

        options = cls.rejection_reason_options()
        if category not in options:
            raise ValueError("Select a valid rejection reason.")

        if (
            explanation is not None
            and len(explanation) > cls.MAX_REASON_EXPLANATION_LENGTH
        ):
            raise ValueError(
                "Rejection explanation must be "
                f"{cls.MAX_REASON_EXPLANATION_LENGTH} characters or fewer."
            )

        if category == cls.other_rejection_code() and explanation is None:
            raise ValueError(
                "Enter an explanation when the rejection reason is Other."
            )

        return category, explanation

    @classmethod
    def decide_stage(
        cls,
        *,
        stage_id: int,
        actor_user_id: int,
        action: str,
        rejection_category=None,
        rejection_explanation=None,
        channel: str = "PORTAL",
        token_id: int | None = None,
        request_id: str | None = None,
        ip_address: str | None = None,
    ) -> ApprovalDecision:
        """Apply one approve/reject decision to a pending approval stage.

        This is the single service-layer decision entry point that portal and
        email-link channels will both use. It validates the exact designated
        approver, order/stage consistency, version and transition rules before
        changing any row, and writes the decision, stage/order status and audit
        entries in one transaction.
        """
        # Import here to avoid a module-level cycle with AuthorizationService.
        from .authorization_service import AuthorizationService

        try:
            stage = db.session.get(ApprovalStage, stage_id)
            if not stage:
                raise ValueError("Approval stage not found.")
            order = db.session.get(Order, stage.order_id)
            if not order:
                raise ValueError("Order not found.")

            normalized_action = ACTION_ALIASES.get(
                str(action or "").strip().upper()
            )
            if not normalized_action:
                raise ValueError("Decision action must be APPROVE or REJECT.")

            normalized_channel = str(channel or "").strip().upper()
            if normalized_channel not in ALLOWED_DECISION_CHANNELS:
                raise ValueError(
                    "Decision channel must be one of: "
                    + ", ".join(ALLOWED_DECISION_CHANNELS)
                    + "."
                )

            if not AuthorizationService.is_assigned_approver_for_stage(
                actor_user_id, stage.id
            ):
                raise ValueError(
                    "You are not the designated approver for this approval stage."
                )

            if stage.status != "PENDING":
                raise ValueError(
                    f"Approval stage is already {stage.status} and cannot be decided again."
                )
            if ApprovalDecision.query.filter_by(approval_stage_id=stage.id).first():
                raise ValueError("Approval stage has already been decided.")

            if order.status in ("REJECTED", "CANCELLED"):
                raise ValueError(
                    f"Order is {order.status} and cannot advance."
                )

            stage_code = (stage.stage_code or "").upper()
            expected_status = cls.pending_status_for_stage(stage_code)
            if not expected_status:
                raise ValueError(
                    f"Unsupported approval stage code: {stage.stage_code}."
                )
            if order.status != expected_status:
                raise ValueError(
                    f"Order status {order.status} does not match pending stage "
                    f"{stage_code}."
                )
            if order.version != stage.order_version:
                raise ValueError(
                    "Order version does not match this approval stage."
                )

            reason_category, reason_explanation = cls.validate_rejection_reason(
                action=normalized_action,
                rejection_category=rejection_category,
                rejection_explanation=rejection_explanation,
            )

            if normalized_action == "REJECTED":
                next_status = "REJECTED"
            else:
                next_status = cls.approved_order_status(stage_code)
                if not next_status:
                    raise ValueError(
                        f"Unsupported approval stage code: {stage.stage_code}."
                    )

            cls.assert_transition(order.status, next_status)

            now = cls._now_iso()
            previous_order_status = order.status
            previous_stage_status = stage.status

            stage.status = normalized_action
            stage.decided_at = now
            order.status = next_status
            order.updated_at = now

            decision = ApprovalDecision(
                approval_stage_id=stage.id,
                actor_user_id=actor_user_id,
                action=normalized_action,
                reason_category=reason_category,
                reason_explanation=reason_explanation,
                channel=normalized_channel,
                decided_at=now,
                order_version=order.version,
            )
            db.session.add(decision)
            db.session.flush()

            stage_audit_action = (
                "APPROVAL_STAGE_APPROVED"
                if normalized_action == "APPROVED"
                else "APPROVAL_STAGE_REJECTED"
            )
            db.session.add(
                AuditLog(
                    actor_user_id=actor_user_id,
                    action=stage_audit_action,
                    entity_type="approval_stage",
                    entity_id=str(stage.id),
                    before_json=json.dumps({"status": previous_stage_status}),
                    after_json=json.dumps(
                        {
                            "order_id": order.id,
                            "order_number": order.order_number,
                            "stage_code": stage_code,
                            "sequence_number": stage.sequence_number,
                            "status": stage.status,
                            "action": normalized_action,
                            "channel": normalized_channel,
                            "order_version": order.version,
                            "reason_category": reason_category,
                            "reason_explanation": reason_explanation,
                            "decision_id": decision.id,
                        }
                    ),
                    channel=normalized_channel,
                    request_id=request_id,
                    ip_address=ip_address,
                )
            )
            db.session.add(
                AuditLog(
                    actor_user_id=actor_user_id,
                    action="ORDER_STATUS_CHANGED",
                    entity_type="order",
                    entity_id=str(order.id),
                    before_json=json.dumps(
                        {
                            "status": previous_order_status,
                            "version": order.version,
                        }
                    ),
                    after_json=json.dumps(
                        {
                            "status": order.status,
                            "version": order.version,
                            "stage_id": stage.id,
                            "stage_code": stage_code,
                            "decision_id": decision.id,
                            "decision": normalized_action,
                            "reason_category": reason_category,
                            "reason_explanation": reason_explanation,
                        }
                    ),
                    channel=normalized_channel,
                    request_id=request_id,
                    ip_address=ip_address,
                )
            )

            # Consume or invalidate approval tokens in the same transaction as
            # the decision. Email-link decisions mark their token used; portal
            # decisions revoke any outstanding email links for the stage.
            try:
                from .token_service import TokenService

                if token_id is not None:
                    token = db.session.get(ApprovalToken, int(token_id))
                    if token is not None:
                        token.used_at = token.used_at or TokenService._now_iso()
                        decision.token_id = token.id
                TokenService.revoke_tokens_for_stage(stage.id, except_token_id=token_id)
            except Exception:
                # Token handling must not hide a successful decision, but it
                # should not leave a token usable. Re-raise to roll back.
                raise

            db.session.commit()
            return decision
        except IntegrityError as exc:
            db.session.rollback()
            raise ValueError(
                "Approval stage has already been decided."
            ) from exc
        except Exception:
            db.session.rollback()
            raise
