import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import (
    AuditLog,
    Customer,
    Department,
    EmailOutbox,
    Product,
    Role,
    User,
    UserRoleAssignment,
)
from ..services.authentication_service import set_password_hash
from ..services.authorization_service import AuthorizationService, roles_required
from ..services.workflow_service import WorkflowService

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ALLOWED_ROLES = ("EMPLOYEE", "LEAD", "ADMIN")
ALLOWED_SCOPES = tuple(WorkflowService.STAGE_APPROVAL_STATUS.keys())


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _audit(
    *,
    action: str,
    entity_type: str,
    entity_id,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    db.session.add(
        AuditLog(
            actor_user_id=current_user.id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            before_json=json.dumps(before) if before is not None else None,
            after_json=json.dumps(after) if after is not None else None,
            channel="PORTAL",
            request_id=request.headers.get("X-Request-ID"),
            ip_address=request.remote_addr,
        )
    )


def _required_text(raw, label: str, max_length: int = 255) -> str:
    text = (raw or "").strip()
    if not text:
        raise ValueError(f"{label} is required.")
    if len(text) > max_length:
        raise ValueError(f"{label} must be {max_length} characters or fewer.")
    return text


def _optional_text(raw, label: str, max_length: int = 255) -> str | None:
    text = (raw or "").strip()
    if not text:
        return None
    if len(text) > max_length:
        raise ValueError(f"{label} must be {max_length} characters or fewer.")
    return text


def _email(raw, *, required: bool) -> str | None:
    text = (raw or "").strip().lower()
    if not text:
        if required:
            raise ValueError("Email is required.")
        return None
    if len(text) > 255 or not EMAIL_PATTERN.fullmatch(text):
        raise ValueError("Enter a valid email address.")
    return text


def _checkbox(name: str) -> bool:
    return request.form.get(name) == "on"


def _parse_int(raw) -> int | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise ValueError("Invalid selection.") from exc


def _price(raw) -> Decimal | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("Default unit price must be a number.") from exc
    if not value.is_finite() or value < 0:
        raise ValueError("Default unit price must be zero or greater.")
    if value != value.quantize(Decimal("0.01")):
        raise ValueError("Default unit price allows at most two decimal places.")
    return value.quantize(Decimal("0.01"))


def _currency(raw) -> str | None:
    text = (raw or "").strip().upper()
    if not text:
        return None
    if len(text) != 3 or not text.isalpha():
        raise ValueError("Currency must be a three-letter code such as USD.")
    return text


def _user_email_exists(email: str, exclude_id: int | None = None) -> bool:
    query = User.query.filter(db.func.lower(User.email) == email.lower())
    if exclude_id is not None:
        query = query.filter(User.id != exclude_id)
    return query.first() is not None


@admin_bp.get("")
@roles_required("ADMIN")
def index():
    counts = {
        "users": User.query.count(),
        "departments": Department.query.count(),
        "products": Product.query.count(),
        "customers": Customer.query.count(),
        "audit_logs": AuditLog.query.count(),
        "outbox": EmailOutbox.query.count(),
    }
    return render_template("admin/index.html", counts=counts)


# ---------------------------------------------------------------------------
# Users and role assignments
# ---------------------------------------------------------------------------


@admin_bp.get("/users")
@roles_required("ADMIN")
def users():
    rows = User.query.order_by(User.id).all()
    assignments = {
        user.id: AuthorizationService.get_assignments(user.id) for user in rows
    }
    return render_template("admin/users.html", users=rows, assignments=assignments)


@admin_bp.route("/users/new", methods=["GET", "POST"])
@roles_required("ADMIN")
def create_user():
    if request.method == "POST":
        try:
            full_name = _required_text(request.form.get("full_name"), "Full name", 200)
            email = _email(request.form.get("email"), required=True)
            password = request.form.get("password") or ""
            if len(password) < 8:
                raise ValueError("Password must be at least 8 characters.")
            if _user_email_exists(email):
                raise ValueError("A user with this email already exists.")

            user = User(
                full_name=full_name,
                email=email,
                password_hash=set_password_hash(password),
                is_active=_checkbox("is_active"),
            )
            db.session.add(user)
            db.session.flush()
            _audit(
                action="ADMIN_USER_CREATED",
                entity_type="user",
                entity_id=user.id,
                after={"email": user.email, "is_active": user.is_active},
            )
            db.session.commit()
            flash(f"User {user.email} created. Assign at least one role next.", "success")
            return redirect(url_for("admin.edit_user", user_id=user.id))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")

    return render_template("admin/user_form.html", user=None)


@admin_bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@roles_required("ADMIN")
def edit_user(user_id: int):
    user = db.get_or_404(User, user_id)
    if request.method == "POST":
        try:
            full_name = _required_text(request.form.get("full_name"), "Full name", 200)
            email = _email(request.form.get("email"), required=True)
            if _user_email_exists(email, exclude_id=user.id):
                raise ValueError("A user with this email already exists.")

            before = {
                "full_name": user.full_name,
                "email": user.email,
                "is_active": user.is_active,
            }
            user.full_name = full_name
            user.email = email
            user.is_active = _checkbox("is_active")
            new_password = request.form.get("password") or ""
            if new_password:
                if len(new_password) < 8:
                    raise ValueError("Password must be at least 8 characters.")
                user.password_hash = set_password_hash(new_password)
            user.updated_at = _now_iso()
            _audit(
                action="ADMIN_USER_UPDATED",
                entity_type="user",
                entity_id=user.id,
                before=before,
                after={
                    "full_name": user.full_name,
                    "email": user.email,
                    "is_active": user.is_active,
                    "password_changed": bool(new_password),
                },
            )
            db.session.commit()
            flash("User updated.", "success")
            return redirect(url_for("admin.edit_user", user_id=user.id))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")

    roles = Role.query.order_by(Role.name).all()
    departments = Department.query.order_by(Department.code).all()
    assignments = (
        UserRoleAssignment.query.filter_by(user_id=user.id)
        .order_by(UserRoleAssignment.id)
        .all()
    )
    return render_template(
        "admin/user_form.html",
        user=user,
        roles=roles,
        departments=departments,
        assignments=assignments,
        allowed_scopes=ALLOWED_SCOPES,
    )


@admin_bp.post("/users/<int:user_id>/toggle")
@roles_required("ADMIN")
def toggle_user(user_id: int):
    user = db.get_or_404(User, user_id)
    before = {"is_active": user.is_active}
    user.is_active = not user.is_active
    user.updated_at = _now_iso()
    _audit(
        action="ADMIN_USER_ACTIVATION_CHANGED",
        entity_type="user",
        entity_id=user.id,
        before=before,
        after={"is_active": user.is_active},
    )
    db.session.commit()
    state = "enabled" if user.is_active else "disabled"
    flash(f"User {user.email} {state}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.post("/users/<int:user_id>/assignments")
@roles_required("ADMIN")
def add_assignment(user_id: int):
    user = db.get_or_404(User, user_id)
    try:
        role_name = (request.form.get("role_name") or "").strip().upper()
        if role_name not in ALLOWED_ROLES:
            raise ValueError("Select a valid role.")
        role = Role.query.filter_by(name=role_name).first()
        if not role:
            raise ValueError("Selected role does not exist.")

        department_id = _parse_int(request.form.get("department_id"))
        department = None
        if department_id is not None:
            department = db.session.get(Department, department_id)
            if not department:
                raise ValueError("Selected department does not exist.")

        scope = (request.form.get("approval_scope") or "").strip().upper() or None
        if role_name == "LEAD":
            if not department or not department.is_active:
                raise ValueError("A LEAD assignment needs an active department.")
            if scope not in ALLOWED_SCOPES:
                raise ValueError(
                    "A LEAD assignment needs an approval scope: "
                    + " or ".join(ALLOWED_SCOPES)
                    + "."
                )
        elif scope:
            raise ValueError("Approval scope applies only to LEAD assignments.")

        existing = UserRoleAssignment.query.filter_by(
            user_id=user.id,
            role_id=role.id,
            department_id=department_id,
            approval_scope=scope,
        ).first()
        if existing:
            if existing.is_active:
                raise ValueError("This role assignment already exists.")
            existing.is_active = True
            assignment = existing
            action = "ADMIN_ROLE_ASSIGNMENT_REACTIVATED"
        else:
            assignment = UserRoleAssignment(
                user_id=user.id,
                role_id=role.id,
                department_id=department_id,
                approval_scope=scope,
                is_active=True,
            )
            db.session.add(assignment)
            db.session.flush()
            action = "ADMIN_ROLE_ASSIGNMENT_ADDED"

        _audit(
            action=action,
            entity_type="user_role_assignment",
            entity_id=assignment.id,
            after={
                "user_id": user.id,
                "role": role_name,
                "department_id": department_id,
                "approval_scope": scope,
            },
        )
        db.session.commit()
        flash(f"Role {role_name} assigned to {user.email}.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("admin.edit_user", user_id=user.id))


@admin_bp.post("/users/<int:user_id>/assignments/<int:assignment_id>/toggle")
@roles_required("ADMIN")
def toggle_assignment(user_id: int, assignment_id: int):
    assignment = db.get_or_404(UserRoleAssignment, assignment_id)
    if assignment.user_id != user_id:
        flash("Role assignment not found for this user.", "warning")
        return redirect(url_for("admin.edit_user", user_id=user_id))
    before = {"is_active": assignment.is_active}
    assignment.is_active = not assignment.is_active
    _audit(
        action="ADMIN_ROLE_ASSIGNMENT_ACTIVATION_CHANGED",
        entity_type="user_role_assignment",
        entity_id=assignment.id,
        before=before,
        after={"is_active": assignment.is_active},
    )
    db.session.commit()
    state = "activated" if assignment.is_active else "deactivated"
    flash(f"Role assignment {state}.", "success")
    return redirect(url_for("admin.edit_user", user_id=user_id))


# ---------------------------------------------------------------------------
# Departments
# ---------------------------------------------------------------------------


def _department_code_exists(code: str, exclude_id: int | None = None) -> bool:
    query = Department.query.filter(db.func.lower(Department.code) == code.lower())
    if exclude_id is not None:
        query = query.filter(Department.id != exclude_id)
    return query.first() is not None


@admin_bp.get("/departments")
@roles_required("ADMIN")
def departments():
    rows = Department.query.order_by(Department.code).all()
    return render_template("admin/departments.html", departments=rows)


@admin_bp.route("/departments/new", methods=["GET", "POST"])
@roles_required("ADMIN")
def create_department():
    if request.method == "POST":
        try:
            code = _required_text(request.form.get("code"), "Code", 50).upper()
            name = _required_text(request.form.get("name"), "Name", 200)
            if _department_code_exists(code):
                raise ValueError("A department with this code already exists.")
            department = Department(
                code=code,
                name=name,
                is_active=_checkbox("is_active"),
            )
            db.session.add(department)
            db.session.flush()
            _audit(
                action="ADMIN_DEPARTMENT_CREATED",
                entity_type="department",
                entity_id=department.id,
                after={
                    "code": department.code,
                    "name": department.name,
                    "is_active": department.is_active,
                },
            )
            db.session.commit()
            flash(f"Department {department.code} created.", "success")
            return redirect(url_for("admin.departments"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return render_template("admin/department_form.html", department=None)


@admin_bp.route("/departments/<int:department_id>/edit", methods=["GET", "POST"])
@roles_required("ADMIN")
def edit_department(department_id: int):
    department = db.get_or_404(Department, department_id)
    if request.method == "POST":
        try:
            code = _required_text(request.form.get("code"), "Code", 50).upper()
            name = _required_text(request.form.get("name"), "Name", 200)
            if _department_code_exists(code, exclude_id=department.id):
                raise ValueError("A department with this code already exists.")
            before = {
                "code": department.code,
                "name": department.name,
                "is_active": department.is_active,
            }
            department.code = code
            department.name = name
            department.is_active = _checkbox("is_active")
            _audit(
                action="ADMIN_DEPARTMENT_UPDATED",
                entity_type="department",
                entity_id=department.id,
                before=before,
                after={
                    "code": department.code,
                    "name": department.name,
                    "is_active": department.is_active,
                },
            )
            db.session.commit()
            flash("Department updated.", "success")
            return redirect(url_for("admin.departments"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return render_template("admin/department_form.html", department=department)


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------


def _product_code_exists(code: str, exclude_id: int | None = None) -> bool:
    query = Product.query.filter(db.func.lower(Product.product_code) == code.lower())
    if exclude_id is not None:
        query = query.filter(Product.id != exclude_id)
    return query.first() is not None


def _product_values():
    code = _required_text(request.form.get("product_code"), "Product code", 50).upper()
    name = _required_text(request.form.get("name"), "Product name", 200)
    description = _optional_text(request.form.get("description"), "Description", 2000)
    unit = _required_text(request.form.get("unit_of_measure"), "Unit of measure", 50)
    price = _price(request.form.get("default_unit_price"))
    currency = _currency(request.form.get("currency"))
    if price is not None and not currency:
        raise ValueError("Enter a currency when a default unit price is set.")
    return code, name, description, unit, price, currency


@admin_bp.get("/products")
@roles_required("ADMIN")
def products():
    rows = Product.query.order_by(Product.product_code).all()
    return render_template("admin/products.html", products=rows)


@admin_bp.route("/products/new", methods=["GET", "POST"])
@roles_required("ADMIN")
def create_product():
    if request.method == "POST":
        try:
            code, name, description, unit, price, currency = _product_values()
            if _product_code_exists(code):
                raise ValueError("A product with this code already exists.")
            product = Product(
                product_code=code,
                name=name,
                description=description,
                unit_of_measure=unit,
                default_unit_price=price,
                currency=currency,
                is_active=_checkbox("is_active"),
            )
            db.session.add(product)
            db.session.flush()
            _audit(
                action="ADMIN_PRODUCT_CREATED",
                entity_type="product",
                entity_id=product.id,
                after={
                    "product_code": product.product_code,
                    "name": product.name,
                    "is_active": product.is_active,
                },
            )
            db.session.commit()
            flash(f"Product {product.product_code} created.", "success")
            return redirect(url_for("admin.products"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return render_template("admin/product_form.html", product=None)


@admin_bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@roles_required("ADMIN")
def edit_product(product_id: int):
    product = db.get_or_404(Product, product_id)
    if request.method == "POST":
        try:
            code, name, description, unit, price, currency = _product_values()
            if _product_code_exists(code, exclude_id=product.id):
                raise ValueError("A product with this code already exists.")
            before = {
                "product_code": product.product_code,
                "name": product.name,
                "unit_of_measure": product.unit_of_measure,
                "is_active": product.is_active,
            }
            product.product_code = code
            product.name = name
            product.description = description
            product.unit_of_measure = unit
            product.default_unit_price = price
            product.currency = currency
            product.is_active = _checkbox("is_active")
            product.updated_at = _now_iso()
            _audit(
                action="ADMIN_PRODUCT_UPDATED",
                entity_type="product",
                entity_id=product.id,
                before=before,
                after={
                    "product_code": product.product_code,
                    "name": product.name,
                    "unit_of_measure": product.unit_of_measure,
                    "is_active": product.is_active,
                },
            )
            db.session.commit()
            flash("Product updated.", "success")
            return redirect(url_for("admin.products"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return render_template("admin/product_form.html", product=product)


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------


def _customer_code_exists(code: str, exclude_id: int | None = None) -> bool:
    query = Customer.query.filter(db.func.lower(Customer.customer_code) == code.lower())
    if exclude_id is not None:
        query = query.filter(Customer.id != exclude_id)
    return query.first() is not None


def _customer_values():
    code = _optional_text(request.form.get("customer_code"), "Customer code", 50)
    if code:
        code = code.upper()
    name = _required_text(request.form.get("name"), "Customer name", 200)
    contact_email = _email(request.form.get("contact_email"), required=False)
    contact_phone = _optional_text(request.form.get("contact_phone"), "Contact phone", 50)
    address = _optional_text(request.form.get("address"), "Address", 500)
    return code, name, contact_email, contact_phone, address


@admin_bp.get("/customers")
@roles_required("ADMIN")
def customers():
    rows = Customer.query.order_by(Customer.name).all()
    return render_template("admin/customers.html", customers=rows)


@admin_bp.route("/customers/new", methods=["GET", "POST"])
@roles_required("ADMIN")
def create_customer():
    if request.method == "POST":
        try:
            code, name, contact_email, contact_phone, address = _customer_values()
            if code and _customer_code_exists(code):
                raise ValueError("A customer with this code already exists.")
            customer = Customer(
                customer_code=code,
                name=name,
                contact_email=contact_email,
                contact_phone=contact_phone,
                address=address,
                is_active=_checkbox("is_active"),
            )
            db.session.add(customer)
            db.session.flush()
            _audit(
                action="ADMIN_CUSTOMER_CREATED",
                entity_type="customer",
                entity_id=customer.id,
                after={"customer_code": customer.customer_code, "name": customer.name},
            )
            db.session.commit()
            flash(f"Customer {customer.name} created.", "success")
            return redirect(url_for("admin.customers"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return render_template("admin/customer_form.html", customer=None)


@admin_bp.route("/customers/<int:customer_id>/edit", methods=["GET", "POST"])
@roles_required("ADMIN")
def edit_customer(customer_id: int):
    customer = db.get_or_404(Customer, customer_id)
    if request.method == "POST":
        try:
            code, name, contact_email, contact_phone, address = _customer_values()
            if code and _customer_code_exists(code, exclude_id=customer.id):
                raise ValueError("A customer with this code already exists.")
            before = {
                "customer_code": customer.customer_code,
                "name": customer.name,
                "is_active": customer.is_active,
            }
            customer.customer_code = code
            customer.name = name
            customer.contact_email = contact_email
            customer.contact_phone = contact_phone
            customer.address = address
            customer.is_active = _checkbox("is_active")
            customer.updated_at = _now_iso()
            _audit(
                action="ADMIN_CUSTOMER_UPDATED",
                entity_type="customer",
                entity_id=customer.id,
                before=before,
                after={
                    "customer_code": customer.customer_code,
                    "name": customer.name,
                    "is_active": customer.is_active,
                },
            )
            db.session.commit()
            flash("Customer updated.", "success")
            return redirect(url_for("admin.customers"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return render_template("admin/customer_form.html", customer=customer)


# ---------------------------------------------------------------------------
# Audit, email log and configuration views
# ---------------------------------------------------------------------------


@admin_bp.get("/audit")
@roles_required("ADMIN")
def audit_logs():
    logs = AuditLog.query.order_by(AuditLog.id.desc()).limit(500).all()
    return render_template("admin/audit_logs.html", logs=logs)


@admin_bp.get("/email-logs")
@roles_required("ADMIN")
def email_logs():
    rows = EmailOutbox.query.order_by(EmailOutbox.id.desc()).limit(200).all()
    return render_template("admin/email_logs.html", outbox=rows)


@admin_bp.get("/config")
@roles_required("ADMIN")
def config():
    database_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    safe_config = {
        "APP_ENV": current_app.config.get("APP_ENV"),
        "PUBLIC_BASE_URL": current_app.config.get("PUBLIC_BASE_URL"),
        "MAIL_PROVIDER": current_app.config.get("MAIL_PROVIDER"),
        "MAIL_FROM_NAME": current_app.config.get("MAIL_FROM_NAME"),
        "MAIL_FROM_ADDRESS": current_app.config.get("MAIL_FROM_ADDRESS"),
        "SMTP_HOST": current_app.config.get("SMTP_HOST") or "(not set)",
        "SMTP_PORT": current_app.config.get("SMTP_PORT"),
        "APPROVAL_TOKEN_TTL_HOURS": current_app.config.get("APPROVAL_TOKEN_TTL_HOURS"),
        "TIMEZONE": current_app.config.get("TIMEZONE"),
        "DATABASE_BACKEND": database_uri.split(":", 1)[0] if database_uri else "(not set)",
    }
    return render_template("admin/config.html", safe_config=safe_config)
