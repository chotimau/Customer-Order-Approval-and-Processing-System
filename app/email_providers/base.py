"""Provider-independent email sending interface."""


class EmailProvider:
    """Small interface hiding provider-specific delivery details."""

    def send_message(self, to, subject, html_body, text_body):
        raise NotImplementedError("Email providers must implement send_message().")