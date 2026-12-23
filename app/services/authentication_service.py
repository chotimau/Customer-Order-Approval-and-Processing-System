import hashlib
import hmac
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import Department, Role, User, UserRoleAssignment


def verify_password(stored_hash: str | None, password: str) -> bool:
    if not stored_hash or not password:
        return False

    # Support the format written by scripts/seed_demo_data.py
    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split("$", 2)
        if len(parts) != 3:
            return False
        _, salt, expected_hex = parts
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            100_000,
        ).hex()
        return hmac.compare_digest(digest, expected_hex)

    return check_password_hash(stored_hash, password)


def set_password_hash(password: str) -> str:
    return generate_password_hash(password)


def authenticate_user(email: str, password: str) -> User | None:
    normalized = (email or "").strip().lower()
    if not normalized:
        return None

    user = User.query.filter(db.func.lower(User.email) == normalized).first()
    if not user or not user.is_active:
        return None

    if not verify_password(user.password_hash, password):
        return None

    return user


def get_user_assignments(user_id: int) -> list[dict]:
    rows = (
        db.session.query(
            Role.name.label("role_name"),
            Department.code.label("department_code"),
            UserRoleAssignment.approval_scope,
        )
        .join(Role, Role.id == UserRoleAssignment.role_id)
        .outerjoin(Department, Department.id == UserRoleAssignment.department_id)
        .filter(
            UserRoleAssignment.user_id == user_id,
            UserRoleAssignment.is_active.is_(True),
        )
        .all()
    )
    return [
        {
            "role": r.role_name,
            "department": r.department_code,
            "approval_scope": r.approval_scope,
        }
        for r in rows
    ]