from urllib.parse import urlparse
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Length

from ..extensions import db
from ..models import AuditLog
from ..services.authentication_service import authenticate_user


class LoginForm(FlaskForm):
    email = StringField(
        "Email",
        validators=[DataRequired(), Length(max=255)],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(min=1, max=255)],
    )
    submit = SubmitField("Sign in")

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/")


@auth_bp.route("/login", methods=["GET", "POST"])

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    form = LoginForm()

    if request.method == "POST" and not form.validate_on_submit():
        flash(f"Form validation failed: {form.errors}", "warning")
        return render_template("auth/login.html", form=form), 400

    if form.validate_on_submit():
        user = authenticate_user(form.email.data, form.password.data)
        if not user:
            flash("Invalid email or inactive account.", "danger")
            return render_template("auth/login.html", form=form), 401

        login_user(user)
        db.session.add(
            AuditLog(
                actor_user_id=user.id,
                action="LOGIN_SUCCESS",
                entity_type="user",
                entity_id=str(user.id),
                channel="PORTAL",
                ip_address=request.remote_addr,
            )
        )
        db.session.commit()

        next_url = request.args.get("next")
        if _is_safe_redirect(next_url):
            return redirect(next_url)
        return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html", form=form)

    if request.method == "POST" and not form.validate_on_submit():
        flash(f"Form validation failed: {form.errors}", "warning")
        return render_template("auth/login.html", form=form), 400

    form = LoginForm()
    if form.validate_on_submit():
        user = authenticate_user(form.email.data, form.password.data)
        if not user:
            flash("Invalid email or inactive account.", "danger")
            return render_template("auth/login.html", form=form), 401

        login_user(user)
        db.session.add(
            AuditLog(
                actor_user_id=user.id,
                action="LOGIN_SUCCESS",
                entity_type="user",
                entity_id=str(user.id),
                channel="PORTAL",
                ip_address=request.remote_addr,
            )
        )
        db.session.commit()

        next_url = request.args.get("next")
        if _is_safe_redirect(next_url):
            return redirect(next_url)
        return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html", form=form)


@auth_bp.post("/logout")
@login_required
def logout():
    user_id = current_user.id
    logout_user()
    db.session.add(
        AuditLog(
            actor_user_id=user_id,
            action="LOGOUT",
            entity_type="user",
            entity_id=str(user_id),
            channel="PORTAL",
            ip_address=request.remote_addr,
        )
    )
    db.session.commit()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))