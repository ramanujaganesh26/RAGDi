"""Transactional email service supporting local SMTP (Mailpit) and test capture."""

from __future__ import annotations

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from ragdi.core.config import get_settings
from ragdi.observability.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SentEmail:
    recipient: str
    subject: str
    body_text: str


class EmailService:
    """Sends verification, invitation, and password recovery emails via SMTP."""

    def __init__(self) -> None:
        self.outbox: list[SentEmail] = []

    def send_email(self, *, recipient: str, subject: str, body_text: str) -> None:
        settings = get_settings()
        self.outbox.append(SentEmail(recipient=recipient, subject=subject, body_text=body_text))
        if settings.app_env == "test":
            return

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.smtp_from_email
        msg["To"] = recipient
        msg.set_content(body_text)

        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                if settings.smtp_username:
                    server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                server.send_message(msg)
        except Exception as exc:
            # Non-fatal in local dev if Mailpit is stopped; token delivery is logged safely without token secret.
            logger.warning("smtp_delivery_failed", recipient=recipient, subject=subject, error=str(exc))


email_service = EmailService()
