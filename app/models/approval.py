from ..extensions import db


class ApprovalStage(db.Model):
    __tablename__ = "approval_stages"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED', 'NOT_REQUIRED', 'CANCELLED')",
            name="ck_approval_stages_status",
        ),
        db.Index("idx_approval_stages_order_status", "order_id", "status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False)
    stage_code = db.Column(db.Text, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False)
    status = db.Column(db.Text, nullable=False, default="PENDING")
    sequence_number = db.Column(db.Integer, nullable=False)
    order_version = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    decided_at = db.Column(db.Text, nullable=True)

    order = db.relationship("Order", back_populates="stages")
    department = db.relationship("Department", lazy=True)
    assignments = db.relationship("ApprovalAssignment", back_populates="stage", lazy=True)
    decisions = db.relationship(
        "ApprovalDecision",
        back_populates="stage",
        lazy=True,
        order_by="ApprovalDecision.id",
    )


class ApprovalAssignment(db.Model):
    __tablename__ = "approval_assignments"
    __table_args__ = (
        db.CheckConstraint(
            "assignment_status IN ('ACTIVE', 'SUPERSEDED', 'CANCELLED')",
            name="ck_approval_assignments_status",
        ),
        db.Index("idx_approval_assignments_stage_approver", "approval_stage_id", "approver_user_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    approval_stage_id = db.Column(db.Integer, db.ForeignKey("approval_stages.id"), nullable=False)
    approver_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    assignment_status = db.Column(db.Text, nullable=False, default="ACTIVE")
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())

    stage = db.relationship("ApprovalStage", back_populates="assignments")
    approver = db.relationship("User", lazy=True)


class ApprovalDecision(db.Model):
    __tablename__ = "approval_decisions"
    __table_args__ = (
        db.CheckConstraint("action IN ('APPROVED', 'REJECTED')", name="ck_approval_decisions_action"),
        db.CheckConstraint("channel IN ('EMAIL_LINK', 'PORTAL')", name="ck_approval_decisions_channel"),
        db.UniqueConstraint("approval_stage_id", name="uq_approval_decisions_stage"),
        db.Index("idx_approval_decisions_stage", "approval_stage_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    approval_stage_id = db.Column(db.Integer, db.ForeignKey("approval_stages.id"), nullable=False)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.Text, nullable=False)
    reason_category = db.Column(db.Text, nullable=True)
    reason_explanation = db.Column(db.Text, nullable=True)
    channel = db.Column(db.Text, nullable=False)
    decided_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    order_version = db.Column(db.Integer, nullable=False)
    token_id = db.Column(db.Integer, db.ForeignKey("approval_tokens.id"), nullable=True)

    stage = db.relationship("ApprovalStage", back_populates="decisions")
    actor = db.relationship("User", lazy=True)
    token = db.relationship("ApprovalToken", lazy=True)
