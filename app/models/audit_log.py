from ..extensions import db


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    __table_args__ = (db.Index("idx_audit_logs_entity", "entity_type", "entity_id"),)

    id = db.Column(db.Integer, primary_key=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.Text, nullable=False)
    entity_type = db.Column(db.Text, nullable=False)
    entity_id = db.Column(db.Text, nullable=False)
    before_json = db.Column(db.Text, nullable=True)
    after_json = db.Column(db.Text, nullable=True)
    channel = db.Column(db.Text, nullable=False)
    request_id = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    ip_address = db.Column(db.Text, nullable=True)

    actor = db.relationship("User", lazy=True)
