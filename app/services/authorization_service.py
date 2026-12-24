from functools import wraps

from flask import abort
from flask_login import current_user, login_required
from sqlalchemy import and_, false, or_, select

from ..extensions import db
from ..models import (
    ApprovalAssignment,
    ApprovalDecision,
    ApprovalStage,
    Department,
    Order,
    Role,
    User,
    UserRoleAssignment,
)
from .workflow_service import WorkflowService


class AuthorizationService:
    @staticmethod
    def is_active_user(user_id: int) -> bool:
        user = db.session.get(User, user_id)
        return bool(user and user.is_active)

    @staticmethod
    def get_assignments(user_id: int) -> list[dict]:
        rows = (
            db.session.query(
                Role.name.label("role"),
                Department.id.label("department_id"),
                Department.code.label("department_code"),
                UserRoleAssignment.approval_scope,
            )
            .join(User, User.id == UserRoleAssignment.user_id)
            .join(Role, Role.id == UserRoleAssignment.role_id)
            .outerjoin(Department, Department.id == UserRoleAssignment.department_id)
            .filter(
                UserRoleAssignment.user_id == user_id,
                UserRoleAssignment.is_active.is_(True),
                User.is_active.is_(True),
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
    def can_access_admin(cls, user_id: int) -> bool:
        return cls.has_role(user_id, "ADMIN")

    @classmethod
    def can_create_order(cls, user_id: int) -> bool:
        # Design permission matrix: Employee role is required (Lead only when
        # also granted employee permission; Admin optional, not enabled here).
        return cls.has_role(user_id, "EMPLOYEE")

    @classmethod
    def _lead_scope_pairs(cls, user_id: int) -> list[tuple[int, str]]:
        """Active LEAD department/scope pairs for a user.

        get_assignments already excludes inactive users, inactive role
        assignments and inactive departments.
        """
        pairs = set()
        for a in cls.get_assignments(user_id):
            if a["role"].upper() != "LEAD":
                continue
            department_id = a["department_id"]
            scope = (a["approval_scope"] or "").upper()
            if department_id is None:
                continue
            if scope not in WorkflowService.STAGE_PENDING_ORDER_STATUS:
                continue
            pairs.add((department_id, scope))
        return sorted(pairs)

    @classmethod
    def _has_valid_lead_stage_access(cls, user_id: int, order: Order) -> bool:
        """Return True when an active stage assignment matches active LEAD scope.

        A stale approval assignment (inactive assignment, decided stage, wrong
        order status or stale order version) grants no access on its own.
        """
        pairs = cls._lead_scope_pairs(user_id)
        if not pairs:
            return False
        if order.status not in WorkflowService.STAGE_PENDING_ORDER_STATUS.values():
            return False
        rows = (
            db.session.query(ApprovalStage.department_id, ApprovalStage.stage_code)
            .join(
                ApprovalAssignment,
                ApprovalAssignment.approval_stage_id == ApprovalStage.id,
            )
            .filter(
                ApprovalStage.order_id == order.id,
                ApprovalStage.status == "PENDING",
                ApprovalStage.order_version == order.version,
                ApprovalAssignment.approver_user_id == user_id,
                ApprovalAssignment.assignment_status == "ACTIVE",
            )
            .all()
        )
        for department_id, stage_code in rows:
            code = (stage_code or "").upper()
            if WorkflowService.STAGE_PENDING_ORDER_STATUS.get(code) != order.status:
                continue
            if (department_id, code) in pairs:
                return True
        return False

    @classmethod
    def can_view_order(cls, user_id: int, order_id: int) -> bool:
        if not cls.is_active_user(user_id):
            return False
        if cls.can_access_admin(user_id):
            return True
        order = db.session.get(Order, order_id)
        if not order:
            return False
        if order.created_by_user_id == user_id:
            return True
        return cls._has_valid_lead_stage_access(user_id, order)

    @classmethod
    def can_approve_stage(cls, user_id: int, *, department_id: int, stage_code: str) -> bool:
        # Administrative access is not approval authority. A lead needs an
        # active LEAD assignment for the exact department and approval scope.
        if not cls.is_active_user(user_id) or department_id is None:
            return False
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
    def is_assigned_approver_for_stage(cls, user_id: int, stage_id: int) -> bool:
        """Return True only for the designated approver of this stage.

        This checks the active user, active LEAD department/scope assignment
        and an ACTIVE assignment to this exact stage. It does not check stage
        or order status, so callers can report state errors separately.
        """
        if not cls.is_active_user(user_id):
            return False
        stage = db.session.get(ApprovalStage, stage_id)
        if not stage:
            return False
        assignment = ApprovalAssignment.query.filter_by(
            approval_stage_id=stage.id,
            approver_user_id=user_id,
            assignment_status="ACTIVE",
        ).first()
        if not assignment:
            return False
        return cls.can_approve_stage(
            user_id,
            department_id=stage.department_id,
            stage_code=stage.stage_code,
        )

    @classmethod
    def can_decide_stage(cls, user_id: int, stage_id: int) -> bool:
        """Return True only when the user may decide this exact pending stage.

        This checks the active user, active LEAD scope, active stage assignment,
        pending stage with no existing decision, current order status and order
        version. It does not apply a decision.
        """
        if not cls.is_assigned_approver_for_stage(user_id, stage_id):
            return False
        stage = db.session.get(ApprovalStage, stage_id)
        if not stage or stage.status != "PENDING":
            return False
        if ApprovalDecision.query.filter_by(approval_stage_id=stage.id).first():
            return False
        order = db.session.get(Order, stage.order_id)
        if not order:
            return False
        expected_status = WorkflowService.STAGE_PENDING_ORDER_STATUS.get(stage.stage_code)
        if not expected_status or order.status != expected_status:
            return False
        if order.version != stage.order_version:
            return False
        return True

    @classmethod
    def apply_order_visibility(cls, query, user_id: int):
        if not cls.is_active_user(user_id):
            return query.filter(false())
        if cls.can_access_admin(user_id):
            return query
        own = Order.created_by_user_id == user_id
        pairs = cls._lead_scope_pairs(user_id)
        if not pairs:
            return query.filter(own)

        stage_scope = or_(
            *[
                and_(
                    ApprovalStage.department_id == department_id,
                    ApprovalStage.stage_code == scope,
                )
                for department_id, scope in pairs
            ]
        )
        stage_status_matches = or_(
            *[
                and_(
                    ApprovalStage.stage_code == stage_code,
                    Order.status == pending_status,
                    Order.version == ApprovalStage.order_version,
                )
                for stage_code, pending_status in WorkflowService.STAGE_PENDING_ORDER_STATUS.items()
            ]
        )
        assigned = (
            select(ApprovalStage.order_id)
            .join(Order, Order.id == ApprovalStage.order_id)
            .join(
                ApprovalAssignment,
                ApprovalAssignment.approval_stage_id == ApprovalStage.id,
            )
            .where(
                ApprovalAssignment.approver_user_id == user_id,
                ApprovalAssignment.assignment_status == "ACTIVE",
                ApprovalStage.status == "PENDING",
                stage_scope,
                stage_status_matches,
            )
        )
        return query.filter(or_(own, Order.id.in_(assigned)))


    @classmethod
    def pending_approval_stages(cls, user_id: int) -> list[tuple]:
        """Return pending approval stages currently assigned to a lead.

        The result is filtered by active lead scope, active assignment, stage
        status, matching order status and matching order version. It is a read
        helper for the portal queue; it does not apply a decision.
        """
        from ..models import Order

        if not cls.is_active_user(user_id):
            return []
        pairs = cls._lead_scope_pairs(user_id)
        if not pairs:
            return []

        rows = (
            db.session.query(ApprovalStage, Order)
            .join(Order, Order.id == ApprovalStage.order_id)
            .join(
                ApprovalAssignment,
                ApprovalAssignment.approval_stage_id == ApprovalStage.id,
            )
            .filter(
                ApprovalStage.status == "PENDING",
                ApprovalAssignment.approver_user_id == user_id,
                ApprovalAssignment.assignment_status == "ACTIVE",
            )
            .order_by(ApprovalStage.id)
            .all()
        )

        result = []
        for stage, order in rows:
            code = (stage.stage_code or "").upper()
            if (stage.department_id, code) not in pairs:
                continue
            if WorkflowService.STAGE_PENDING_ORDER_STATUS.get(code) != order.status:
                continue
            if stage.order_version != order.version:
                continue
            if not cls.can_decide_stage(user_id, stage.id):
                continue
            result.append((stage, order))
        return result


def roles_required(*roles: str):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            if not AuthorizationService.has_role(current_user.id, *roles):
                abort(403)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator
