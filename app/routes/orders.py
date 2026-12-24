from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..extensions import db
from ..models import Customer, Order, Product
from ..models.order import ORDER_STATUSES
from ..services.authorization_service import AuthorizationService
from ..services.order_service import OrderService
from ..services.workflow_service import WorkflowService

orders_bp = Blueprint("orders", __name__, url_prefix="/orders")

ALLOWED_ORDER_FORM_FIELDS = frozenset(
    {
        "csrf_token",
        "customer_id",
        "product_id",
        "quantity",
        "customer_reference",
        "requested_delivery_date",
        "notes",
        "currency",
    }
)


def _reject_unexpected_fields() -> None:
    unexpected = sorted(set(request.form.keys()) - ALLOWED_ORDER_FORM_FIELDS)
    if unexpected:
        raise ValueError("Unexpected form field(s): " + ", ".join(unexpected) + ".")


def _parse_items_from_form() -> list[dict]:
    product_ids = request.form.getlist("product_id")
    quantities = request.form.getlist("quantity")
    if len(product_ids) != len(quantities):
        raise ValueError("Invalid item rows submitted.")

    items: list[dict] = []
    for index, (product_raw, quantity_raw) in enumerate(zip(product_ids, quantities), start=1):
        product_raw = (product_raw or "").strip()
        quantity_raw = (quantity_raw or "").strip()
        if not product_raw and not quantity_raw:
            continue
        if not product_raw:
            raise ValueError(f"Line {index}: select an active catalogue product.")
        if not quantity_raw:
            raise ValueError(f"Line {index}: enter a quantity.")
        try:
            product_id = int(product_raw)
            quantity = Decimal(quantity_raw)
        except (TypeError, ValueError, InvalidOperation) as exc:
            raise ValueError(f"Line {index}: product or quantity is invalid.") from exc
        items.append({"product_id": product_id, "quantity": quantity})

    if not items:
        raise ValueError("Order must contain at least one line item.")
    return items


def _active_catalogue():
    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name).all()
    return customers, products


@orders_bp.get("")
@login_required
def index():
    status = (request.args.get("status") or "").strip().upper()
    search = (request.args.get("q") or "").strip()

    query = Order.query.order_by(Order.id.desc())
    query = AuthorizationService.apply_order_visibility(query, current_user.id)

    if status:
        if status not in ORDER_STATUSES:
            flash("Unknown status filter was ignored.", "warning")
            status = ""
        else:
            query = query.filter(Order.status == status)

    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Order.order_number.ilike(pattern),
                Order.customer.has(Customer.name.ilike(pattern)),
            )
        )

    orders = query.all()
    return render_template(
        "orders/list.html",
        orders=orders,
        status=status,
        search=search,
        statuses=ORDER_STATUSES,
    )


@orders_bp.get("/<int:order_id>")
@login_required
def detail(order_id: int):
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.", "warning")
        return redirect(url_for("orders.index"))

    if not AuthorizationService.can_view_order(current_user.id, order.id):
        flash("You do not have permission to view this order.", "danger")
        return redirect(url_for("orders.index"))

    return render_template(
        "orders/detail.html",
        order=order,
        rejection_options=WorkflowService.rejection_reason_options(),
        other_code=WorkflowService.other_rejection_code(),
    )


@orders_bp.route("/new", methods=["GET", "POST"])
@login_required
def create_draft():
    if not AuthorizationService.can_create_order(current_user.id):
        flash("Only employees can create orders.", "danger")
        return redirect(url_for("dashboard.index"))

    customers, products = _active_catalogue()

    if request.method == "POST":
        try:
            _reject_unexpected_fields()
            items = _parse_items_from_form()
            order = OrderService.create_draft_order(
                customer_id=request.form.get("customer_id"),
                created_by_user_id=current_user.id,
                items=items,
                customer_reference=request.form.get("customer_reference"),
                requested_delivery_date=request.form.get("requested_delivery_date"),
                notes=request.form.get("notes"),
                currency=request.form.get("currency") or "USD",
                request_id=request.headers.get("X-Request-ID"),
                ip_address=request.remote_addr,
            )
        except (KeyError, ValueError, InvalidOperation) as exc:
            flash(str(exc) or "Invalid order data.", "danger")
        else:
            flash(f"Draft order {order.order_number} created.", "success")
            return redirect(url_for("orders.detail", order_id=order.id))

    return render_template(
        "orders/create.html",
        customers=customers,
        products=products,
    )


@orders_bp.post("/<int:order_id>/submit")
@login_required
def submit(order_id: int):
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.", "warning")
        return redirect(url_for("orders.index"))

    if (
        not AuthorizationService.can_create_order(current_user.id)
        or order.created_by_user_id != current_user.id
    ):
        flash("Only the employee who created this draft can submit it.", "danger")
        return redirect(url_for("orders.detail", order_id=order.id))

    try:
        OrderService.submit_order(
            order_id=order.id,
            actor_user_id=current_user.id,
            request_id=request.headers.get("X-Request-ID"),
            ip_address=request.remote_addr,
        )
        flash(f"Order {order.order_number} submitted for approval.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("orders.detail", order_id=order.id))


@orders_bp.route("/<int:order_id>/edit", methods=["GET", "POST"])
@login_required
def edit_draft(order_id: int):
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.", "warning")
        return redirect(url_for("orders.index"))

    if (
        not AuthorizationService.can_create_order(current_user.id)
        or order.created_by_user_id != current_user.id
    ):
        flash("Only the employee who created this draft can edit it.", "danger")
        return redirect(url_for("orders.detail", order_id=order.id))

    if order.status != "DRAFT":
        flash("Only DRAFT orders can be edited.", "warning")
        return redirect(url_for("orders.detail", order_id=order.id))

    customers, products = _active_catalogue()

    if request.method == "POST":
        try:
            _reject_unexpected_fields()
            items = _parse_items_from_form()
            OrderService.update_draft_order(
                order_id=order.id,
                actor_user_id=current_user.id,
                customer_id=request.form.get("customer_id"),
                items=items,
                customer_reference=request.form.get("customer_reference"),
                requested_delivery_date=request.form.get("requested_delivery_date"),
                notes=request.form.get("notes"),
                currency=request.form.get("currency") or order.currency or "USD",
                request_id=request.headers.get("X-Request-ID"),
                ip_address=request.remote_addr,
            )
        except (KeyError, ValueError, InvalidOperation) as exc:
            flash(str(exc) or "Invalid order data.", "danger")
        else:
            flash(f"Draft order {order.order_number} updated.", "success")
            return redirect(url_for("orders.detail", order_id=order.id))

    return render_template(
        "orders/edit_draft.html",
        order=order,
        items=order.items,
        customers=customers,
        products=products,
    )
