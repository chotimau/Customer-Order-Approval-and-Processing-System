"""Public email approval review and confirmation routes."""

from flask import Blueprint, flash, render_template, request

from ..extensions import db, csrf
from ..models import ApprovalStage, Order
from ..services.authorization_service import AuthorizationService
from ..services.token_service import TokenService
from ..services.workflow_service import WorkflowService

email_actions_bp = Blueprint("email_actions", __name__)


def _first_form_value(*names):
    for name in names:
        if name in request.form:
            value = request.form.get(name)
            if value is not None:
                return value
    return None


@email_actions_bp.get("/email-approval/<token>")
def review(token):
    try:
        approval_token = TokenService.validate_token(token)
    except ValueError as exc:
        return render_template("email_approval/invalid.html", error=str(exc)), 400

    stage = approval_token.stage
    order = stage.order
    approver = approval_token.approver

    return render_template(
        "email_approval/review.html",
        token=token,
        approval_token=approval_token,
        order=order,
        stage=stage,
        approver=approver,
        rejection_options=WorkflowService.rejection_reason_options(),
        other_code=WorkflowService.other_rejection_code(),
    )


@email_actions_bp.post("/email-approval/<token>/confirm")
@csrf.exempt
def confirm(token):
    try:
        approval_token = TokenService.validate_token(token)
    except ValueError as exc:
        return render_template("email_approval/invalid.html", error=str(exc)), 400

    stage = approval_token.stage
    order = stage.order

    action_raw = _first_form_value("action", "decision")
    category_raw = _first_form_value(
        "rejection_category",
        "reason_category",
        "rejection_reason",
        "reason",
    )
    explanation_raw = _first_form_value(
        "rejection_explanation",
        "reason_explanation",
        "explanation",
    )

    try:
        decision = WorkflowService.decide_stage(
            stage_id=stage.id,
            actor_user_id=approval_token.approver_user_id,
            action=str(action_raw or "").strip().upper(),
            rejection_category=category_raw,
            rejection_explanation=explanation_raw,
            channel="EMAIL_LINK",
            token_id=approval_token.id,
            request_id=request.headers.get("X-Request-ID"),
            ip_address=request.remote_addr,
        )
    except ValueError as exc:
        return render_template(
            "email_approval/result.html",
            success=False,
            message=str(exc),
            order=order,
            stage=stage,
        ), 400

    return render_template(
        "email_approval/result.html",
        success=True,
        message=f"Decision recorded: {decision.action}.",
        order=order,
        stage=stage,
        decision=decision,
    )