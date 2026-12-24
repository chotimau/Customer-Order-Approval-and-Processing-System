"""Provider-independent email service."""

import logging

from flask import current_app

from ..email_providers.base import EmailProvider
from ..email_providers.console_provider import ConsoleEmailProvider
from ..email_providers.smtp_provider import SMTPEmailProvider

logger = logging.getLogger(__name__)


class EmailService:
    """Facade over the configured email provider."""

    sent_messages = ConsoleEmailProvider.messages

    def __init__(self, provider=None):
        self.provider = provider or self.get_provider()
        # Allow instance-style calls while keeping class-level convenience.
        self.send_message = self.provider.send_message
        self.send = self.send_message
        self.send_email = self.send_message

    @classmethod
    def get_provider(cls):
        config = current_app.config
        provider_name = str(config.get("MAIL_PROVIDER", "console")).strip().lower()
        if provider_name in ("console", "test", "memory"):
            return ConsoleEmailProvider()
        if provider_name in ("smtp", "gmail", "google", "microsoft365", "m365"):
            return SMTPEmailProvider(
                host=config.get("SMTP_HOST", ""),
                port=config.get("SMTP_PORT", 587),
                username=config.get("SMTP_USERNAME", ""),
                password=config.get("SMTP_PASSWORD", ""),
                from_address=config.get("MAIL_FROM_ADDRESS", ""),
                from_name=config.get("MAIL_FROM_NAME", ""),
            )
        raise ValueError(f"Unsupported MAIL_PROVIDER: {provider_name}")

    @classmethod
    def send_message(cls, to, subject, html_body, text_body):
        provider = cls.get_provider()
        return provider.send_message(to, subject, html_body, text_body)

    @classmethod
    def send(cls, to, subject, html_body, text_body):
        return cls.send_message(to, subject, html_body, text_body)

    @classmethod
    def send_email(cls, to, subject, html_body, text_body):
        return cls.send_message(to, subject, html_body, text_body)