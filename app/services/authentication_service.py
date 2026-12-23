from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import User


def verify_password(stored_hash: str | None, password: str) -> bool:
    if not stored_hash or not password:
        return False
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
