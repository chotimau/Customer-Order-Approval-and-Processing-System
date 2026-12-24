"""SMTP email provider configured through environment variables."""

import smtplib
from email.message import EmailMessage

from .base import EmailProvider


class SMTPEmailProvider(EmailProvider):
    def __init__(
        self,
        host="",
        port=587,
        username="",
        password="",
        from_address="",
        from_name="",
        use_tls=True,
    ):
        self.host = host or ""
        self.port = int(port or 587)
        self.username = username or ""
        self.password = password or ""
        self.from_address = from_address or ""
        self.from_name = from_name or ""
        self.use_tls = bool(use_tls)

    def _sender(self):
        if self.from_name:
            return f"{self.from_name} <{self.from_address}>"
        return self.from_address

    def send_message(self, to, subject, html_body, text_body):
        if not self.host:
            raise ValueError("SMTP_HOST is not configured.")
        if not self.from_address:
            raise ValueError("MAIL_FROM_ADDRESS is not configured.")

        message = EmailMessage()
        message["From"] = self._sender()
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text_body or "")
        if html_body:
            message.add_alternative(html_body, subtype="html")

        with smtplib.SMTP(self.host, self.port, timeout=30) as server:
            if self.use_tls:
                server.starttls()
            if self.username:
                server.login(self.username, self.password)
            server.send_message(message)
        return None