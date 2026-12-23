from decimal import Decimal, InvalidOperation
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Customer, Order, Product
from ..services.authorization_service import AuthorizationService
from ..services.order_service import OrderService

orders_bp = Blueprint("orders", __name__, url_prefix="/orders")


@orders_bp.route("/")
@login_required
def index():
    status = (request.args.get("status") or "").strip().upper()
    query = Order.query.order_by(Order.id.desc())

    if status:
        query = query.filter(Order.status == status)

    if not AuthorizationService.has_role(current_user.id, "ADMIN", "LEAD"):
        query = query.filter(Order.created_by_user_id == current_user.id)

    orders = query.all()
    return render_template("orders/list.html", orders=orders, status=status)


@orders_bp.route("/<int:order_id>")
@login_required
def detail(order_id: int):
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.", "warning")
        return redirect(url_for("orders.index"))

    is_privileged = AuthorizationService.has_role(current_user.id, "ADMIN", "LEAD")
    if not is_privileged and order.created_by_user_id != current_user.id:
        flash("You do not have permission to view this order.", "danger")
        return redirect(url_for("orders.index"))

    return render_template("orders/detail.html", order=order)


@orders_bp.route("/new", methods=["GET", "POST"])
@login_required
def create_draft():
    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name).all()

    if request.method == "POST":
        try:
            customer_id = int(request.form["customer_id"])
            product_id_raw = request.form.get("product_id") or ""
            quantity_raw = (request.form.get("quantity") or "").strip()
            unit_price_raw = (request.form.get("unit_price") or "").strip()

            quantity = Decimal(quantity_raw)
            item = {
                "product_id": int(product_id_raw) if product_id_raw else None,
                "product_code": (request.form.get("product_code") or "CUSTOM").strip(),
                "product_name": (request.form.get("product_name") or "Line Item").strip(),
                "quantity": quantity,
            }
            if unit_price_raw:
                item["unit_price"] = Decimal(unit_price_raw)

            order = OrderService.create_draft_order(
                customer_id=customer_id,
                created_by_user_id=current_user.id,
                items=[item],
                customer_reference=request.form.get("customer_reference"),
                requested_delivery_date=request.form.get("requested_delivery_date"),
                notes=request.form.get("notes"),
                currency=request.form.get("currency") or "USD",
                request_id=request.headers.get("X-Request-ID"),
                ip_address=request.remote_addr,
            )
            flash(f"Draft order {order.order_number} created.", "success")
            return redirect(url_for("orders.detail", order_id=order.id))
        except (KeyError, ValueError, InvalidOperation) as exc:
            flash(str(exc), "danger")

    return render_template(
        "orders/create.html",
        customers=customers,
        products=products,
    )


@orders_bp.route("/<int:order_id>/submit", methods=["POST"])
@login_required
def submit(order_id: int):
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.", "warning")
        return redirect(url_for("orders.index"))

    is_privileged = AuthorizationService.has_role(current_user.id, "ADMIN", "LEAD")
    if not is_privileged and order.created_by_user_id != current_user.id:
        flash("You do not have permission to submit this order.", "danger")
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

    is_privileged = AuthorizationService.has_role(current_user.id, "ADMIN", "LEAD")
    if not is_privileged and order.created_by_user_id != current_user.id:
        flash("You do not have permission to edit this order.", "danger")
        return redirect(url_for("orders.detail", order_id=order.id))

    if order.status != "DRAFT":
        flash("Only DRAFT orders can be edited.", "warning")
        return redirect(url_for("orders.detail", order_id=order.id))

    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name).all()

    if request.method == "POST":
        try:
            customer_id = int(request.form["customer_id"])
            product_id_raw = request.form.get("product_id") or ""
            quantity = Decimal((request.form.get("quantity") or "").strip())
            unit_price_raw = (request.form.get("unit_price") or "").strip()

            item = {
                "product_id": int(product_id_raw) if product_id_raw else None,
                "product_code": (request.form.get("product_code") or "CUSTOM").strip(),
                "product_name": (request.form.get("product_name") or "Line Item").strip(),
                "quantity": quantity,
            }
            if unit_price_raw:
                item["unit_price"] = Decimal(unit_price_raw)

            OrderService.update_draft_order(
                order_id=order.id,
                actor_user_id=current_user.id,
                customer_id=customer_id,
                items=[item],
                customer_reference=request.form.get("customer_reference"),
                requested_delivery_date=request.form.get("requested_delivery_date"),
                notes=request.form.get("notes"),
                currency=request.form.get("currency") or order.currency or "USD",
                request_id=request.headers.get("X-Request-ID"),
                ip_address=request.remote_addr,
            )
            flash(f"Draft order {order.order_number} updated.", "success")
            return redirect(url_for("orders.detail", order_id=order.id))
        except (KeyError, ValueError, InvalidOperation) as exc:
            flash(str(exc), "danger")

    first_item = order.items[0] if order.items else None
    return render_template(
        "orders/edit_draft.html",
        order=order,
        first_item=first_item,
        customers=customers,
        products=products,
    )