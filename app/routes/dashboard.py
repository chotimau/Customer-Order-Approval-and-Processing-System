from flask import Blueprint, render_template
from flask_login import current_user, login_required

from ..services.authentication_service import get_user_assignments

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/dashboard")
@login_required
def index():
    assignments = get_user_assignments(current_user.id)
    return render_template("dashboard/index.html", assignments=assignments)