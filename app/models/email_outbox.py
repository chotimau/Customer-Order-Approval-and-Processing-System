from ..extensions import db


class EmailOutbox(db.Model):
    __tablename__ = "email_outbox"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('QUEUED', 'SENDING', 'SENT', 'FAILED', 'CANCELLED')",
            name="ck_email_outbox_status",
        ),
        db.Index("idx_email_outbox_status_next", "status", "next_attempt_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_key = db.Column(db.Text, nullable=False, unique=True)
    recipient_email = db.Column(db.Text, nullable=False)
    template_name = db.Column(db.Text, nullable=False)
    subject = db.Column(db.Text, nullable=False)
    related_order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=True)
    related_approval_stage_id = db.Column(db.Integer, db.ForeignKey("approval_stages.id"), nullable=True)
    payload_json = db.Column(db.Text, nullable=False)
    status = db.Column(db.Text, nullable=False, default="QUEUED")
    attempt_count = db.Column(db.Integer, nullable=False, default=0)
    next_attempt_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    last_error = db.Column(db.Text, nullable=True)
    provider_message_id = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    sent_at = db.Column(db.Text, nullable=True)

    order = db.relationship("Order", lazy=True)
    approval_stage = db.relationship("ApprovalStage", lazy=True)
    attempts = db.relationship(
        "EmailDeliveryAttempt",
        back_populates="outbox",
        lazy=True,
        cascade="all, delete-orphan",
    )


class EmailDeliveryAttempt(db.Model):
    __tablename__ = "email_delivery_attempts"
    __table_args__ = (db.Index("idx_email_delivery_attempts_outbox", "outbox_id"),)

    id = db.Column(db.Integer, primary_key=True)
    outbox_id = db.Column(db.Integer, db.ForeignKey("email_outbox.id"), nullable=False)
    attempted_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    status = db.Column(db.Text, nullable=False)
    provider_message_id = db.Column(db.Text, nullable=True)
    error_summary = db.Column(db.Text, nullable=True)

    outbox = db.relationship("EmailOutbox", back_populates="attempts")
