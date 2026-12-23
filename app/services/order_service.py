from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from ..extensions import db
from ..models import AuditLog, Customer, Order, OrderItem, Product


class OrderService:
    @staticmethod
    def _next_order_number() -> str:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
        suffix = uuid4().hex[:6].upper()
        return f"ORD-{stamp}-{suffix}"

    @staticmethod
    def _audit(
        *,
        actor_user_id: int,
        action: str,
        entity_id: int,
        after_json: str | None = None,
        request_id: str | None = None,
        ip_address: str | None = None,
    ) -> None:
        db.session.add(
            AuditLog(
                actor_user_id=actor_user_id,
                action=action,
                entity_type="order",
                entity_id=str(entity_id),
                after_json=after_json,
                channel="PORTAL",
                request_id=request_id,
                ip_address=ip_address,
            )
        )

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
        customer = db.session.get(Customer, customer_id)
        if not customer or not customer.is_active:
            raise ValueError("Invalid or inactive customer.")

        if not items:
            raise ValueError("Order must contain at least one line item.")

        order = Order(
            order_number=cls._next_order_number(),
            customer_id=customer.id,
            created_by_user_id=created_by_user_id,
            status="DRAFT",
            customer_reference=(customer_reference or "").strip() or None,
            requested_delivery_date=(requested_delivery_date or "").strip() or None,
            notes=(notes or "").strip() or None,
            currency=(currency or "USD").strip().upper(),
            version=1,
        )
        db.session.add(order)
        db.session.flush()

        subtotal = Decimal("0.00")

        for raw in items:
            qty = Decimal(str(raw["quantity"]))
            if qty <= 0:
                raise ValueError("Item quantity must be greater than zero.")

            product = None
            if raw.get("product_id"):
                product = db.session.get(Product, int(raw["product_id"]))

            unit_price_raw = raw.get("unit_price")
            if unit_price_raw is None and product is not None:
                unit_price_raw = product.default_unit_price

            unit_price = (
                Decimal(str(unit_price_raw))
                if unit_price_raw is not None
                else Decimal("0.00")
            )
            line_total = (qty * unit_price).quantize(Decimal("0.01"))
            subtotal += line_total

            db.session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=product.id if product else None,
                    product_code_snapshot=(
                        product.product_code if product else raw["product_code"]
                    ).strip(),
                    product_name_snapshot=(
                        product.name if product else raw["product_name"]
                    ).strip(),
                    description_snapshot=(
                        product.description if product else raw.get("description")
                    ),
                    quantity=qty,
                    unit_of_measure_snapshot=(
                        product.unit_of_measure
                        if product
                        else raw.get("unit_of_measure", "UNIT")
                    ),
                    unit_price_snapshot=unit_price.quantize(Decimal("0.01")),
                    line_total=line_total,
                )
            )

        order.subtotal = subtotal.quantize(Decimal("0.01"))
        order.total_amount = order.subtotal

        cls._audit(
            actor_user_id=created_by_user_id,
            action="ORDER_DRAFT_CREATED",
            entity_id=order.id,
            after_json=(
                f'{{"order_number":"{order.order_number}",'
                f'"status":"{order.status}","total":"{order.total_amount}"}}'
            ),
            request_id=request_id,
            ip_address=ip_address,
        )
        db.session.commit()
        return order

    @classmethod
    def submit_order(
        cls,
        *,
        order_id: int,
        actor_user_id: int,
        request_id: str | None = None,
        ip_address: str | None = None,
    ) -> Order:
        order = db.session.get(Order, order_id)
        if not order:
            raise ValueError("Order not found.")
        if order.status != "DRAFT":
            raise ValueError(f"Only DRAFT orders can be submitted (current: {order.status}).")
        if not order.items:
            raise ValueError("Cannot submit an order with no line items.")

        order.status = "PENDING_APPROVAL"
        order.submitted_at = datetime.now(timezone.utc)
        order.version = (order.version or 1) + 1

        cls._audit(
            actor_user_id=actor_user_id,
            action="ORDER_SUBMITTED",
            entity_id=order.id,
            after_json=(
                f'{{"order_number":"{order.order_number}",'
                f'"status":"{order.status}","version":{order.version}}}'
            ),
            request_id=request_id,
            ip_address=ip_address,
        )
        db.session.commit()
        return order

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
        order = db.session.get(Order, order_id)
        if not order:
            raise ValueError("Order not found.")
        if order.status != "DRAFT":
            raise ValueError(f"Only DRAFT orders can be edited (current: {order.status}).")

        customer = db.session.get(Customer, customer_id)
        if not customer or not customer.is_active:
            raise ValueError("Invalid or inactive customer.")
        if not items:
            raise ValueError("Order must contain at least one line item.")

        order.customer_id = customer.id
        order.customer_reference = (customer_reference or "").strip() or None
        order.requested_delivery_date = (requested_delivery_date or "").strip() or None
        order.notes = (notes or "").strip() or None
        order.currency = (currency or "USD").strip().upper()

        # Replace line items cleanly so totals stay in sync with snapshots
        order.items.clear()
        subtotal = Decimal("0.00")

        for raw in items:
            qty = Decimal(str(raw["quantity"]))
            if qty <= 0:
                raise ValueError("Item quantity must be greater than zero.")

            product = None
            if raw.get("product_id"):
                product = db.session.get(Product, int(raw["product_id"]))

            unit_price_raw = raw.get("unit_price")
            if unit_price_raw is None and product is not None:
                unit_price_raw = product.default_unit_price

            unit_price = (
                Decimal(str(unit_price_raw))
                if unit_price_raw is not None
                else Decimal("0.00")
            )
            line_total = (qty * unit_price).quantize(Decimal("0.01"))
            subtotal += line_total

            db.session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=product.id if product else None,
                    product_code_snapshot=(
                        product.product_code if product else raw["product_code"]
                    ).strip(),
                    product_name_snapshot=(
                        product.name if product else raw["product_name"]
                    ).strip(),
                    description_snapshot=(
                        product.description if product else raw.get("description")
                    ),
                    quantity=qty,
                    unit_of_measure_snapshot=(
                        product.unit_of_measure
                        if product
                        else raw.get("unit_of_measure", "UNIT")
                    ),
                    unit_price_snapshot=unit_price.quantize(Decimal("0.01")),
                    line_total=line_total,
                )
            )

        order.subtotal = subtotal.quantize(Decimal("0.01"))
        order.total_amount = order.subtotal
        order.version = (order.version or 1) + 1

        cls._audit(
            actor_user_id=actor_user_id,
            action="ORDER_DRAFT_UPDATED",
            entity_id=order.id,
            after_json=(
                f'{{"order_number":"{order.order_number}",'
                f'"status":"{order.status}","total":"{order.total_amount}",'
                f'"version":{order.version}}}'
            ),
            request_id=request_id,
            ip_address=ip_address,
        )
        db.session.commit()
        return order