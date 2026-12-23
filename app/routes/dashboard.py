from flask import Blueprint, render_template
from flask_login import current_user, login_required

from ..models import Order
from ..services.authorization_service import AuthorizationService

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/dashboard")
@login_required
def index():
    assignments = AuthorizationService.get_assignments(current_user.id)
    recent_orders = (
        Order.query.filter(Order.created_by_user_id == current_user.id)
        .order_by(Order.id.desc())
        .limit(10)
        .all()
    )
    return render_template(
        "dashboard/index.html",
        assignments=assignments,
        recent_orders=recent_orders,
    )
