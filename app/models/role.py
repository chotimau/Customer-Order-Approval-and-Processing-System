from ..extensions import db


class Role(db.Model):
    __tablename__ = "roles"
    __table_args__ = (
        db.CheckConstraint("name IN ('EMPLOYEE', 'LEAD', 'ADMIN')", name="ck_roles_name"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False, unique=True)


class UserRoleAssignment(db.Model):
    __tablename__ = "user_role_assignments"
    __table_args__ = (db.Index("idx_user_role_assignments_user", "user_id"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    approval_scope = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())

    user = db.relationship("User", lazy=True)
    role = db.relationship("Role", lazy=True)
    department = db.relationship("Department", lazy=True)
