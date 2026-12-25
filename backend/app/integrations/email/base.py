"""Email sending behind an interface (ARCHITECTURE §9). Fakes are refused in production
(Settings validation)."""

import asyncio
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from typing import Protocol

import structlog

from app.core.config import Settings

logger = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    to: str
    subject: str
    text: str
    # Optional HTML alternative (the text part is always sent too).
    html: str | None = None
    # Display name for the From header, e.g. "Iron Temple via FitnessOS". The address itself is
    # always the configured sender (Gmail and most providers refuse other addresses).
    from_name: str | None = None
    reply_to: str | None = None
    # (filename, content type, bytes)
    attachments: tuple[tuple[str, str, bytes], ...] = ()


class EmailSender(Protocol):
    async def send(self, message: OutgoingEmail) -> None: ...


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        self._s = settings

    def _send_sync(self, message: OutgoingEmail) -> None:
        msg = EmailMessage()
        # Blank EMAIL_FROM: send as the SMTP account (Gmail rewrites other addresses to it anyway).
        sender = (
            self._s.email_from.strip()
            or f"FitnessOS <{self._s.smtp_username or 'no-reply@localhost'}>"
        )
        if message.from_name:
            address = parseaddr(sender)[1] or (self._s.smtp_username or "no-reply@localhost")
            sender = formataddr((message.from_name, address))
        msg["From"] = sender
        msg["To"] = message.to
        msg["Subject"] = message.subject
        if message.reply_to:
            msg["Reply-To"] = message.reply_to
        msg.set_content(message.text)
        if message.html:
            msg.add_alternative(message.html, subtype="html")
        for filename, content_type, data in message.attachments:
            maintype, _, subtype = content_type.partition("/")
            msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
        with smtplib.SMTP(
            self._s.smtp_host, self._s.smtp_port, timeout=self._s.smtp_timeout_seconds
        ) as smtp:
            if self._s.smtp_starttls:
                smtp.starttls()
            if self._s.smtp_username and self._s.smtp_password:
                smtp.login(self._s.smtp_username, self._s.smtp_password.get_secret_value())
            smtp.send_message(msg)

    async def send(self, message: OutgoingEmail) -> None:
        await asyncio.to_thread(self._send_sync, message)


@dataclass
class MemoryEmailSender:
    """Test double: keeps messages in memory."""

    outbox: list[OutgoingEmail] = field(default_factory=list)

    async def send(self, message: OutgoingEmail) -> None:
        self.outbox.append(message)


class ConsoleEmailSender:
    """Logs that an email would be sent. The body is NOT logged (it contains secrets)."""

    async def send(self, message: OutgoingEmail) -> None:
        logger.info("email_not_sent_console_backend", subject=message.subject)


def build_email_sender(settings: Settings) -> EmailSender:
    if settings.email_backend == "memory":
        return MemoryEmailSender()
    if settings.email_backend == "console":
        return ConsoleEmailSender()
    return SmtpEmailSender(settings)


async def send_safely(sender: EmailSender, message: OutgoingEmail) -> None:
    """Background-task wrapper: delivery failures are logged, never raised to the client.
    Phase 15 moves delivery to the notifications pipeline with retries + delivery tracking."""
    try:
        await sender.send(message)
    except Exception as exc:
        logger.error("email_send_failed", subject=message.subject, error=type(exc).__name__)
