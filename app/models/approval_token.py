from ..extensions import db


class ApprovalToken(db.Model):
    __tablename__ = "approval_tokens"
    __table_args__ = (db.Index("idx_approval_tokens_stage", "approval_stage_id"),)

    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.Text, nullable=False, unique=True)
    approval_stage_id = db.Column(db.Integer, db.ForeignKey("approval_stages.id"), nullable=False)
    approver_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    order_version = db.Column(db.Integer, nullable=False)
    expires_at = db.Column(db.Text, nullable=False)
    used_at = db.Column(db.Text, nullable=True)
    revoked_at = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())

    stage = db.relationship("ApprovalStage", lazy=True)
    approver = db.relationship("User", lazy=True)
