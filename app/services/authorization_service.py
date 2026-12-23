from functools import wraps

from flask import abort
from flask_login import current_user
from sqlalchemy import or_, select

from ..extensions import db
from ..models import (
    ApprovalAssignment,
    ApprovalStage,
    Department,
    Order,
    Role,
    UserRoleAssignment,
)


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
                or_(
                    UserRoleAssignment.department_id.is_(None),
                    Department.is_active.is_(True),
                ),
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
    def can_create_order(cls, user_id: int) -> bool:
        # Design permission matrix: Employee role is required (Lead only when
        # also granted employee permission; Admin optional, not enabled here).
        return cls.has_role(user_id, "EMPLOYEE")

    @classmethod
    def can_view_order(cls, user_id: int, order_id: int) -> bool:
        if cls.has_role(user_id, "ADMIN"):
            return True
        order = db.session.get(Order, order_id)
        if not order:
            return False
        if order.created_by_user_id == user_id:
            return True
        assigned = (
            select(ApprovalAssignment.id)
            .join(ApprovalStage, ApprovalStage.id == ApprovalAssignment.approval_stage_id)
            .where(
                ApprovalAssignment.approver_user_id == user_id,
                ApprovalAssignment.assignment_status == "ACTIVE",
                ApprovalStage.order_id == order_id,
            )
            .limit(1)
        )
        return db.session.execute(assigned).first() is not None

    @classmethod
    def can_approve_stage(cls, user_id: int, *, department_id: int, stage_code: str) -> bool:
        # Administrative access is not approval authority. A lead needs an
        # active LEAD assignment for the exact department and approval scope.
        target_scope = (stage_code or "").upper()
        for a in cls.get_assignments(user_id):
            if a["role"].upper() != "LEAD":
                continue
            if a["department_id"] != department_id:
                continue
            if (a["approval_scope"] or "").upper() == target_scope:
                return True
        return False

    @classmethod
    def apply_order_visibility(cls, query, user_id: int):
        if cls.has_role(user_id, "ADMIN"):
            return query
        own = Order.created_by_user_id == user_id
        if cls.has_role(user_id, "LEAD"):
            assigned = (
                select(ApprovalStage.order_id)
                .join(
                    ApprovalAssignment,
                    ApprovalAssignment.approval_stage_id == ApprovalStage.id,
                )
                .where(
                    ApprovalAssignment.approver_user_id == user_id,
                    ApprovalAssignment.assignment_status == "ACTIVE",
                )
            )
            return query.filter(or_(own, Order.id.in_(assigned)))
        return query.filter(own)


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
