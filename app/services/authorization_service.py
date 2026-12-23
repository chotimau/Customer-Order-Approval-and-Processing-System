from functools import wraps
from flask import abort
from flask_login import current_user

from ..extensions import db
from ..models import Department, Role, UserRoleAssignment


class AuthorizationService:
    @staticmethod
    def get_assignments(user_id: int) -> list[dict]:
        rows = (
            db.session.query(
                Role.name.label("role"),
                Department.id.label("department_id"),
                Department.code.label("department_code"),
                UserRoleAssignment.approval_scope,
            )
            .join(Role, Role.id == UserRoleAssignment.role_id)
            .outerjoin(Department, Department.id == UserRoleAssignment.department_id)
            .filter(
                UserRoleAssignment.user_id == user_id,
                UserRoleAssignment.is_active.is_(True),
            )
            .all()
        )
        return [
            {
                "role": r.role,
                "department_id": r.department_id,
                "department_code": r.department_code,
                "approval_scope": r.approval_scope,
            }
            for r in rows
        ]

    @classmethod
    def has_role(cls, user_id: int, *roles: str) -> bool:
        allowed = {r.upper() for r in roles}
        return any(a["role"].upper() in allowed for a in cls.get_assignments(user_id))

    @classmethod
    def can_approve_department(cls, user_id: int, department_id: int) -> bool:
        for a in cls.get_assignments(user_id):
            role = a["role"].upper()
            if role == "ADMIN":
                return True
            if role == "LEAD":
                if a["approval_scope"] == "ALL" or a["department_id"] == department_id:
                    return True
        return False


def roles_required(*roles: str):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                abort(401)
            if not AuthorizationService.has_role(current_user.id, *roles):
                abort(403)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator