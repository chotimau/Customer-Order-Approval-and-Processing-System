from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import ApprovalStage, Order
from ..services.authorization_service import AuthorizationService
from ..services.workflow_service import WorkflowService

approvals_bp = Blueprint("approvals", __name__)


def _lead_required():
    if not AuthorizationService.has_role(current_user.id, "LEAD"):
        abort(403)
    return True


def _first_form_value(*names):
    for name in names:
        if name in request.form:
            value = request.form.get(name)
            if value is not None:
                return value
    return None


@approvals_bp.get("/approvals")
@login_required
def queue():
    if not _lead_required():
        return redirect(url_for("dashboard.index"))

    pending_stages = AuthorizationService.pending_approval_stages(current_user.id)
    return render_template(
        "approvals/index.html",
        pending_stages=pending_stages,
        rejection_options=WorkflowService.rejection_reason_options(),
        other_code=WorkflowService.other_rejection_code(),
    )


@approvals_bp.post("/orders/<int:order_id>/approvals/<int:stage_id>/decide")
@login_required
def decide(order_id: int, stage_id: int):
    if not _lead_required():
        return redirect(url_for("dashboard.index"))

    order = db.session.get(Order, order_id)
    stage = db.session.get(ApprovalStage, stage_id)
    if not order or not stage or stage.order_id != order.id:
        flash("Approval stage not found.", "warning")
        return redirect(url_for("approvals.queue"))

    if not AuthorizationService.can_view_order(current_user.id, order.id):
        flash("You do not have permission to view this order.", "danger")
        return redirect(url_for("approvals.queue"))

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
    channel_raw = _first_form_value("channel") or "PORTAL"

    try:
        decision = WorkflowService.decide_stage(
            stage_id=stage.id,
            actor_user_id=current_user.id,
            action=str(action_raw or "").strip().upper(),
            rejection_category=category_raw,
            rejection_explanation=explanation_raw,
            channel=str(channel_raw or "PORTAL").strip().upper(),
            request_id=request.headers.get("X-Request-ID"),
            ip_address=request.remote_addr,
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("orders.detail", order_id=order.id))

    flash(
        f"Decision recorded: {decision.action}.",
        "success",
    )
    return redirect(url_for("orders.detail", order_id=order.id))
