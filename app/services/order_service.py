import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from ..extensions import db
from ..models import (
    ApprovalAssignment,
    ApprovalStage,
    AuditLog,
    Customer,
    Department,
    Order,
    OrderItem,
    Product,
    Role,
    User,
    UserRoleAssignment,
)
from .authorization_service import AuthorizationService
from .notification_service import NotificationService
from .token_service import TokenService
from .workflow_service import WorkflowService


class OrderService:
    MAX_REFERENCE_LENGTH = 100
    MAX_NOTES_LENGTH = 2000

    @staticmethod
    def _next_order_number() -> str:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
        suffix = uuid4().hex[:6].upper()
        return f"ORD-{stamp}-{suffix}"

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @staticmethod
    def _audit(
        *,
        actor_user_id: int,
        action: str,
        entity_id: int,
        before_json: dict | None = None,
        after_json: dict | None = None,
        request_id: str | None = None,
        ip_address: str | None = None,
        channel: str = "PORTAL",
    ) -> None:
        db.session.add(
            AuditLog(
                actor_user_id=actor_user_id,
                action=action,
                entity_type="order",
                entity_id=str(entity_id),
                before_json=json.dumps(before_json) if before_json is not None else None,
                after_json=json.dumps(after_json) if after_json is not None else None,
                channel=channel,
                request_id=request_id,
                ip_address=ip_address,
            )
        )

    @staticmethod
    def _clean_optional_text(value, *, field_name: str, max_length: int) -> str | None:
        text = (value or "").strip()
        if not text:
            return None
        if len(text) > max_length:
            raise ValueError(f"{field_name} must be {max_length} characters or fewer.")
        return text

    @staticmethod
    def _clean_currency(value) -> str:
        currency = (value or "USD").strip().upper()
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError("Currency must be a three-letter code such as USD.")
        return currency

    @staticmethod
    def _clean_date(value) -> str | None:
        # The business rule for requested dates is not confirmed. Only the
        # date format is validated here; no past-date or lead-time rule is
        # imposed until the supervisor confirms it.
        text = (value or "").strip()
        if not text:
            return None
        try:
            date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError("Requested delivery date must be a valid date (YYYY-MM-DD).") from exc
        return text

    @staticmethod
    def _build_items(items: list[dict]) -> tuple[list[dict], Decimal | None]:
        if not items:
            raise ValueError("Order must contain at least one line item.")

        built: list[dict] = []
        subtotal = Decimal("0.00")
        all_priced = True

        for index, raw in enumerate(items, start=1):
            try:
                product_id = int(raw.get("product_id"))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Line {index}: select an active catalogue product.") from exc

            product = db.session.get(Product, product_id)
            if not product or not product.is_active:
                raise ValueError(f"Line {index}: product is invalid or inactive.")

            try:
                qty = Decimal(str(raw.get("quantity", "")).strip())
            except (InvalidOperation, ValueError) as exc:
                raise ValueError(f"Line {index}: quantity must be a number.") from exc

            if not qty.is_finite() or qty <= 0:
                raise ValueError(f"Line {index}: quantity must be greater than zero.")
            if qty != qty.quantize(Decimal("0.001")):
                raise ValueError(f"Line {index}: quantity allows at most three decimal places.")
            if qty > Decimal("999999999.999"):
                raise ValueError(f"Line {index}: quantity is too large.")

            unit_price = product.default_unit_price
            if unit_price is not None:
                unit_price = Decimal(unit_price).quantize(Decimal("0.01"))
                line_total = (qty * unit_price).quantize(Decimal("0.01"))
                subtotal += line_total
            else:
                all_priced = False
                line_total = None

            built.append(
                {
                    "product": product,
                    "quantity": qty,
                    "unit_price": unit_price,
                    "line_total": line_total,
                }
            )

        total = subtotal.quantize(Decimal("0.01")) if all_priced else None
        return built, total

    @staticmethod
    def _add_items(order: Order, built: list[dict]) -> None:
        for row in built:
            product = row["product"]
            order.items.append(
                OrderItem(
                    product_id=product.id,
                    product_code_snapshot=product.product_code,
                    product_name_snapshot=product.name,
                    description_snapshot=product.description,
                    quantity=row["quantity"],
                    unit_of_measure_snapshot=product.unit_of_measure,
                    unit_price_snapshot=row["unit_price"],
                    line_total=row["line_total"],
                )
            )

    @staticmethod
    def _designated_stage_approver(stage_code: str) -> dict:
        """Return the single active designated lead for an approval stage.

        Routing comes from the existing role-assignment structure: an active
        LEAD user with an active department and the matching approval_scope.
        Exactly one designated lead must exist, so submission fails safely
        instead of guessing or implementing any-one/all approval policy.
        """
        scope = (stage_code or "").upper()
        label = {
            WorkflowService.FIRST_STAGE: "first-approval",
            WorkflowService.PACKAGING_STAGE: "packaging-approval",
        }.get(scope, "approval")
        rows = (
            db.session.query(UserRoleAssignment.user_id, Department.id)
            .join(Role, Role.id == UserRoleAssignment.role_id)
            .join(User, User.id == UserRoleAssignment.user_id)
            .join(Department, Department.id == UserRoleAssignment.department_id)
            .filter(
                Role.name == "LEAD",
                UserRoleAssignment.approval_scope == scope,
                UserRoleAssignment.is_active.is_(True),
                User.is_active.is_(True),
                Department.is_active.is_(True),
            )
            .all()
        )
        pairs = sorted({(row[0], row[1]) for row in rows})
        if not pairs:
            raise ValueError(
                f"Cannot submit: no active {label} lead is assigned. "
                "Ask an administrator to configure an approver."
            )
        if len(pairs) > 1:
            raise ValueError(
                f"Cannot submit: more than one active {label} lead is configured. "
                "Ask an administrator to designate exactly one approver."
            )
        user_id, department_id = pairs[0]
        return {"user_id": user_id, "department_id": department_id}

    @classmethod
    def create_draft_order(
        cls,
        *,
        customer_id: int,
        created_by_user_id: int,
        items: list[dict],
        customer_reference: str | None = None,
        requested_delivery_date: str | None = None,
        notes: str | None = None,
        currency: str = "USD",
        request_id: str | None = None,
        ip_address: str | None = None,
    ) -> Order:
        try:
            if not AuthorizationService.can_create_order(created_by_user_id):
                raise ValueError("Only employees can create orders.")
            try:
                customer_id_int = int(customer_id)
            except (TypeError, ValueError) as exc:
                raise ValueError("Select a valid customer.") from exc

            customer = db.session.get(Customer, customer_id_int)
            if not customer or not customer.is_active:
                raise ValueError("Invalid or inactive customer.")

            built_items, total = cls._build_items(items)
            reference = cls._clean_optional_text(
                customer_reference,
                field_name="Customer reference",
                max_length=cls.MAX_REFERENCE_LENGTH,
            )
            delivery_date = cls._clean_date(requested_delivery_date)
            clean_notes = cls._clean_optional_text(
                notes,
                field_name="Notes",
                max_length=cls.MAX_NOTES_LENGTH,
            )
            clean_currency = cls._clean_currency(currency)

            order = Order(
                order_number=cls._next_order_number(),
                customer_id=customer.id,
                created_by_user_id=created_by_user_id,
                status="DRAFT",
                customer_reference=reference,
                requested_delivery_date=delivery_date,
                notes=clean_notes,
                currency=clean_currency,
                subtotal=total,
                total_amount=total,
                version=1,
            )
            db.session.add(order)
            db.session.flush()
            cls._add_items(order, built_items)

            cls._audit(
                actor_user_id=created_by_user_id,
                action="ORDER_DRAFT_CREATED",
                entity_id=order.id,
                after_json={
                    "order_number": order.order_number,
                    "status": order.status,
                    "total": str(order.total_amount) if order.total_amount is not None else None,
                },
                request_id=request_id,
                ip_address=ip_address,
            )
            db.session.commit()
            return order
        except Exception:
            db.session.rollback()
            raise

    @classmethod
    def update_draft_order(
        cls,
        *,
        order_id: int,
        actor_user_id: int,
        customer_id: int,
        items: list[dict],
        customer_reference: str | None = None,
        requested_delivery_date: str | None = None,
        notes: str | None = None,
        currency: str = "USD",
        request_id: str | None = None,
        ip_address: str | None = None,
    ) -> Order:
        try:
            order = db.session.get(Order, order_id)
            if not order:
                raise ValueError("Order not found.")
            if not AuthorizationService.can_create_order(actor_user_id):
                raise ValueError("Only employees can edit orders.")
            if order.created_by_user_id != actor_user_id:
                raise ValueError("Only the employee who created this draft can edit it.")
            if order.status != "DRAFT":
                raise ValueError(f"Only DRAFT orders can be edited (current: {order.status}).")

            try:
                customer_id_int = int(customer_id)
            except (TypeError, ValueError) as exc:
                raise ValueError("Select a valid customer.") from exc

            customer = db.session.get(Customer, customer_id_int)
            if not customer or not customer.is_active:
                raise ValueError("Invalid or inactive customer.")

            built_items, total = cls._build_items(items)
            reference = cls._clean_optional_text(
                customer_reference,
                field_name="Customer reference",
                max_length=cls.MAX_REFERENCE_LENGTH,
            )
            delivery_date = cls._clean_date(requested_delivery_date)
            clean_notes = cls._clean_optional_text(
                notes,
                field_name="Notes",
                max_length=cls.MAX_NOTES_LENGTH,
            )
            clean_currency = cls._clean_currency(currency or order.currency)

            before = {"status": order.status, "version": order.version}
            order.customer_id = customer.id
            order.customer_reference = reference
            order.requested_delivery_date = delivery_date
            order.notes = clean_notes
            order.currency = clean_currency

            # Replace line items so snapshots and totals stay in sync.
            order.items.clear()
            cls._add_items(order, built_items)

            order.subtotal = total
            order.total_amount = total
            order.version = (order.version or 1) + 1
            order.updated_at = cls._now_iso()

            cls._audit(
                actor_user_id=actor_user_id,
                action="ORDER_DRAFT_UPDATED",
                entity_id=order.id,
                before_json=before,
                after_json={
                    "order_number": order.order_number,
                    "status": order.status,
                    "total": str(order.total_amount) if order.total_amount is not None else None,
                    "version": order.version,
                },
                request_id=request_id,
                ip_address=ip_address,
            )
            db.session.commit()
            return order
        except Exception:
            db.session.rollback()
            raise

    @classmethod
    def submit_order(
        cls,
        *,
        order_id: int,
        actor_user_id: int,
        request_id: str | None = None,
        ip_address: str | None = None,
    ) -> Order:
        try:
            order = db.session.get(Order, order_id)
            if not order:
                raise ValueError("Order not found.")
            if not AuthorizationService.can_create_order(actor_user_id):
                raise ValueError("Only employees can submit orders.")
            if order.created_by_user_id != actor_user_id:
                raise ValueError("Only the employee who created this draft can submit it.")
            if order.status != "DRAFT":
                raise ValueError(f"Only DRAFT orders can be submitted (current: {order.status}).")
            if not order.items:
                raise ValueError("Cannot submit an order with no line items.")

            WorkflowService.assert_transition(order.status, "PENDING_FIRST_APPROVAL")

            approver = cls._designated_stage_approver(WorkflowService.FIRST_STAGE)
            department_id = approver["department_id"]

            order.status = "PENDING_FIRST_APPROVAL"
            order.submitted_at = cls._now_iso()
            order.updated_at = order.submitted_at
            order.version = (order.version or 1) + 1

            stage = ApprovalStage(
                order_id=order.id,
                stage_code=WorkflowService.FIRST_STAGE,
                department_id=department_id,
                status="PENDING",
                sequence_number=1,
                order_version=order.version,
            )
            db.session.add(stage)
            db.session.flush()

            db.session.add(
                ApprovalAssignment(
                    approval_stage_id=stage.id,
                    approver_user_id=approver["user_id"],
                    assignment_status="ACTIVE",
                )
            )

            raw_approval_token, approval_token = TokenService.create_token(
                approval_stage_id=stage.id,
                approver_user_id=approver["user_id"],
                order_version=order.version,
            )

            cls._audit(
                actor_user_id=actor_user_id,
                action="ORDER_SUBMITTED",
                entity_id=order.id,
                after_json={
                    "order_number": order.order_number,
                    "status": order.status,
                    "version": order.version,
                    "stage_code": stage.stage_code,
                    "stage_id": stage.id,
                    "assigned_approver_ids": [approver["user_id"]],
                },
                request_id=request_id,
                ip_address=ip_address,
            )
            db.session.commit()

            try:
                from ..models import User

                approver_user = db.session.get(User, approver["user_id"])
                NotificationService.send_first_approval_request(
                    order,
                    stage,
                    approver_user,
                    raw_approval_token,
                    approval_token,
                )
            except Exception:
                pass

            return order
        except Exception:
            db.session.rollback()
            raise
