from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, url_for
from flask_login import current_user

from . import models  # noqa: F401
from .config import Config
from .extensions import csrf, db, login_manager, migrate
from .models import User
from .routes.admin import admin_bp
from .routes.approvals import approvals_bp
from .routes.auth import auth_bp
from .routes.email_actions import email_actions_bp
from .routes.dashboard import dashboard_bp
from .routes.orders import orders_bp
from .services.authorization_service import AuthorizationService


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    if not user_id or not user_id.isdigit():
        return None
    user = db.session.get(User, int(user_id))
    if user and user.is_active:
        return user
    return None


def create_app(config_class=Config) -> Flask:
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message_category = "warning"
    csrf.init_app(app)

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(approvals_bp)
    app.register_blueprint(email_actions_bp)
    app.register_blueprint(admin_bp)

    @app.context_processor
    def inject_helpers():
        def user_has_role(*roles: str) -> bool:
            if not current_user.is_authenticated:
                return False
            return AuthorizationService.has_role(current_user.id, *roles)

        def can_decide_stage(stage_id: int) -> bool:
            if not current_user.is_authenticated:
                return False
            return AuthorizationService.can_decide_stage(current_user.id, stage_id)

        return {
            "user_has_role": user_has_role,
            "can_decide_stage": can_decide_stage,
        }

    @app.get("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("auth.login"))

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    return app
