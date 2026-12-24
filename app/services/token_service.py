"""Approval token generation, hashing, validation and revocation."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from flask import current_app

from ..extensions import db
from ..models import ApprovalAssignment, ApprovalStage, ApprovalToken, Order, User


class TokenService:
    """Dedicated service for single-use approval tokens."""

    DEFAULT_BYTES = 32

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @staticmethod
    def _parse_iso(value) -> datetime | None:
        if not value:
            return None
        text = str(value).strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed

    @classmethod
    def token_ttl_hours(cls) -> int:
        try:
            return int(current_app.config.get("APPROVAL_TOKEN_TTL_HOURS", 48))
        except (TypeError, ValueError):
            return 48

    @classmethod
    def generate_raw_token(cls) -> str:
        return secrets.token_urlsafe(cls.DEFAULT_BYTES)

    generate_token = generate_raw_token

    @staticmethod
    def hash_token(raw_token) -> str:
        return hashlib.sha256(str(raw_token).encode("utf-8")).hexdigest()

    @classmethod
    def _revoke_tokens(cls, tokens):
        now = cls._now_iso()
        for token in tokens:
            if token.used_at is None and token.revoked_at is None:
                token.revoked_at = now

    @classmethod
    def revoke_tokens_for_stage(cls, stage_id, except_token_id=None):
        query = ApprovalToken.query.filter_by(approval_stage_id=stage_id)
        if except_token_id is not None:
            query = query.filter(ApprovalToken.id != except_token_id)
        tokens = query.all()
        cls._revoke_tokens(tokens)
        return len(tokens)

    @classmethod
    def revoke_tokens_for_order(cls, order_id):
        stage_ids = [
            row[0]
            for row in db.session.query(ApprovalStage.id).filter_by(order_id=order_id).all()
        ]
        count = 0
        for stage_id in stage_ids:
            count += cls.revoke_tokens_for_stage(stage_id)
        return count

    @classmethod
    def create_token(
        cls,
        *,
        approval_stage_id,
        approver_user_id,
        order_version,
        expires_in_hours=None,
        ttl_hours=None,
    ):
        stage = db.session.get(ApprovalStage, approval_stage_id)
        if not stage:
            raise ValueError("Approval stage not found.")
        order = db.session.get(Order, stage.order_id)
        if not order:
            raise ValueError("Order not found.")

        # Avoid duplicate active tokens for the same stage.
        cls.revoke_tokens_for_stage(stage.id)

        hours = expires_in_hours
        if hours is None:
            hours = ttl_hours
        if hours is None:
            hours = cls.token_ttl_hours()
        try:
            hours = int(hours)
        except (TypeError, ValueError):
            hours = cls.token_ttl_hours()
        if hours <= 0:
            hours = cls.token_ttl_hours()

        raw_token = cls.generate_raw_token()
        token_hash = cls.hash_token(raw_token)
        expires_at = (cls._now() + timedelta(hours=hours)).isoformat(timespec="seconds")

        token = ApprovalToken(
            token_hash=token_hash,
            approval_stage_id=stage.id,
            approver_user_id=approver_user_id,
            order_version=int(order_version),
            expires_at=expires_at,
        )
        db.session.add(token)
        db.session.flush()
        return raw_token, token

    create_approval_token = create_token

    @classmethod
    def get_token_by_raw(cls, raw_token):
        if not raw_token:
            return None
        token_hash = cls.hash_token(raw_token)
        return ApprovalToken.query.filter_by(token_hash=token_hash).first()

    get_by_raw_token = get_token_by_raw
    find_token = get_token_by_raw

    @classmethod
    def validate_token(
        cls,
        raw_token,
        *,
        order_id=None,
        stage_id=None,
        approver_user_id=None,
        order_version=None,
        allow_used=False,
    ):
        token = cls.get_token_by_raw(raw_token)
        if not token:
            raise ValueError("Invalid approval token.")

        if token.revoked_at is not None:
            raise ValueError("Approval token has been revoked.")
        if token.used_at is not None and not allow_used:
            raise ValueError("Approval token has already been used.")

        expires_at = cls._parse_iso(token.expires_at)
        if expires_at is not None and expires_at <= cls._now():
            raise ValueError("Approval token has expired.")

        stage = db.session.get(ApprovalStage, token.approval_stage_id)
        if not stage:
            raise ValueError("Approval stage not found.")
        order = db.session.get(Order, stage.order_id)
        if not order:
            raise ValueError("Order not found.")

        if stage_id is not None and token.approval_stage_id != int(stage_id):
            raise ValueError("Approval token does not match this approval stage.")
        if order_id is not None and stage.order_id != int(order_id):
            raise ValueError("Approval token does not match this order.")
        if approver_user_id is not None and token.approver_user_id != int(approver_user_id):
            raise ValueError("Approval token does not match the intended approver.")
        if order_version is not None and token.order_version != int(order_version):
            raise ValueError("Approval token does not match the current order version.")

        # Recheck binding to the current order/stage state.
        if token.order_version != stage.order_version:
            raise ValueError("Approval token does not match the current order version.")
        if token.order_version != order.version:
            raise ValueError("Approval token does not match the current order version.")

        approver = db.session.get(User, token.approver_user_id)
        if not approver or not approver.is_active:
            raise ValueError("Approver assignment is inactive or revoked.")

        assignment = ApprovalAssignment.query.filter_by(
            approval_stage_id=stage.id,
            approver_user_id=token.approver_user_id,
            assignment_status="ACTIVE",
        ).first()
        if not assignment:
            raise ValueError("Approver assignment is inactive or revoked.")

        if stage.status != "PENDING":
            raise ValueError(f"Approval stage is already {stage.status} and cannot be decided again.")

        if order.status in ("REJECTED", "CANCELLED"):
            raise ValueError(f"Order is {order.status} and cannot advance.")

        expected_status = None
        try:
            from .workflow_service import WorkflowService

            expected_status = WorkflowService.STAGE_PENDING_ORDER_STATUS.get(
                (stage.stage_code or "").upper()
            )
        except Exception:
            expected_status = None
        if expected_status and order.status != expected_status:
            raise ValueError(
                f"Order status {order.status} does not match pending stage {stage.stage_code}."
            )

        return token

    verify_token = validate_token

    @classmethod
    def mark_used(cls, token_or_id, used_at=None):
        if isinstance(token_or_id, ApprovalToken):
            token = token_or_id
        else:
            token = db.session.get(ApprovalToken, int(token_or_id))
        if not token:
            raise ValueError("Approval token not found.")
        token.used_at = used_at or cls._now_iso()
        return token

    @classmethod
    def revoke_token(cls, token_or_id):
        if isinstance(token_or_id, ApprovalToken):
            token = token_or_id
        else:
            token = db.session.get(ApprovalToken, int(token_or_id))
        if not token:
            raise ValueError("Approval token not found.")
        if token.used_at is None:
            token.revoked_at = cls._now_iso()
        return token

    revoke = revoke_token
    invalidate_token = revoke_token
    invalidate = revoke_token