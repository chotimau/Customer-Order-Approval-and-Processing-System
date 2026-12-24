"""Console/test email provider that records sent messages in memory."""

import logging

from .base import EmailProvider

logger = logging.getLogger(__name__)


class ConsoleEmailProvider(EmailProvider):
    """Provider used for local development and tests.

    Messages are appended to a shared class-level list so tests can inspect
    them without depending on a particular provider instance.
    """

    messages = []

    def __init__(self):
        self.sent_messages = self.messages

    def send_message(self, to, subject, html_body, text_body):
        record = {
            "to": to,
            "subject": subject,
            "html_body": html_body,
            "text_body": text_body,
        }
        self.messages.append(record)
        logger.info("Console email to %s: %s", to, subject)
        return "console-message-id"