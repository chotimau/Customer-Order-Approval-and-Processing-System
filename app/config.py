import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _database_url() -> str:
    default = f"sqlite:///{(BASE_DIR / 'instance' / 'customer_orders.db').as_posix()}"
    url = os.getenv("DATABASE_URL", default)
    # The documented example uses sqlite:///instance/<file>. Flask-SQLAlchemy
    # resolves relative SQLite paths under instance/, so normalize that form.
    prefix = "sqlite:///instance/"
    if url.startswith(prefix):
        return "sqlite:///" + (BASE_DIR / "instance" / url[len(prefix):]).as_posix()
    return url


def _int_env(name: str, default: str) -> int:
    raw = os.getenv(name, default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


class Config:
    APP_ENV = os.getenv("APP_ENV", "development")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # Non-local deployments must use HTTPS and secure cookies.
    SESSION_COOKIE_SECURE = APP_ENV not in ("development", "testing")
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:5000")

    MAIL_PROVIDER = os.getenv("MAIL_PROVIDER", "console")
    MAIL_FROM_NAME = os.getenv("MAIL_FROM_NAME", "Customer Order Approval Demo")
    MAIL_FROM_ADDRESS = os.getenv("MAIL_FROM_ADDRESS", "demo-sender@example.test")
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = _int_env("SMTP_PORT", "587")
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")

    APPROVAL_TOKEN_TTL_HOURS = _int_env("APPROVAL_TOKEN_TTL_HOURS", "48")
    TIMEZONE = os.getenv("TIMEZONE", "Asia/Karachi")

    # Temporary demo rejection categories (design section 3.2 leaves the final
    # business categories unconfirmed). These are configuration values, not
    # workflow logic. REJECTION_REASON_OTHER_CODE requires an explanation.
    REJECTION_REASON_OPTIONS = {
        "INCORRECT_INFORMATION": "Incorrect information",
        "MISSING_INFORMATION": "Missing information",
        "REQUIRES_CLARIFICATION": "Requires clarification",
        "OTHER": "Other",
    }
    REJECTION_REASON_OTHER_CODE = "OTHER"
