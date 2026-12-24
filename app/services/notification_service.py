"""Approval notification helpers."""

from datetime import datetime

from flask import current_app, render_template, url_for

from ..models import User
from .email_service import EmailService


class NotificationService:
    @classmethod
    def _base_url(cls) -> str:
        return str(current_app.config.get("PUBLIC_BASE_URL", "http://127.0.0.1:5000")).rstrip("/")

    @classmethod
    def send_first_approval_request(cls, order, stage, approver, raw_token, approval_token=None):
        review_url = f"{cls._base_url()}/email-approval/{raw_token}"
        expires_at = getattr(approval_token, "expires_at", None)
        approver_user = approver if isinstance(approver, User) else None
        if approver_user is None:
            approver_user = None

        employee_name = "—"
        if getattr(order, "created_by", None) is not None:
            employee_name = order.created_by.full_name

        subject = f"[Approval required] Customer order {order.order_number}"

        context = {
            "order": order,
            "stage": stage,
            "approver": approver_user,
            "employee_name": employee_name,
            "review_url": review_url,
            "expires_at": expires_at,
            "submitted_at": getattr(order, "submitted_at", None),
        }
        html_body = render_template("emails/approval_request.html", **context)
        text_body = render_template("emails/approval_request.txt", **context)

        recipient_email = getattr(approver, "email", None)
        if recipient_email is None and approver_user is not None:
            recipient_email = approver_user.email

        return EmailService.send_message(
            recipient_email,
            subject,
            html_body,
            text_body,
        )