from ..extensions import db


class ApprovalStage(db.Model):
    __tablename__ = "approval_stages"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False)
    stage_code = db.Column(db.Text, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False)
    status = db.Column(db.Text, nullable=False, default="PENDING")
    sequence_number = db.Column(db.Integer, nullable=False)
    order_version = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    decided_at = db.Column(db.Text, nullable=True)


class ApprovalAssignment(db.Model):
    __tablename__ = "approval_assignments"

    id = db.Column(db.Integer, primary_key=True)
    approval_stage_id = db.Column(db.Integer, db.ForeignKey("approval_stages.id"), nullable=False)
    approver_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    assignment_status = db.Column(db.Text, nullable=False, default="ACTIVE")
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())


class ApprovalDecision(db.Model):
    __tablename__ = "approval_decisions"

    id = db.Column(db.Integer, primary_key=True)
    approval_stage_id = db.Column(db.Integer, db.ForeignKey("approval_stages.id"), nullable=False)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.Text, nullable=False)
    reason = db.Column(db.Text, nullable=True)
    channel = db.Column(db.Text, nullable=False)
    decided_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    order_version = db.Column(db.Integer, nullable=False)
    token_id = db.Column(db.Integer, db.ForeignKey("approval_tokens.id"), nullable=True)