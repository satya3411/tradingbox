import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any


class GmailConfigurationError(RuntimeError):
    """Raised when Gmail SMTP settings are missing."""


class GmailSendError(RuntimeError):
    """Raised when Gmail SMTP send fails."""


@dataclass(frozen=True)
class GmailSettings:
    smtp_host: str
    smtp_port: int
    username: str
    app_password: str
    sender_email: str
    sender_name: str
    use_tls: bool


def _configured(value: str | None) -> bool:
    cleaned = (value or "").strip()
    return bool(cleaned and not cleaned.lower().startswith("your_"))


def _first_configured(*names: str) -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if _configured(value):
            return value
    return ""


def _parse_bool(value: str | None, default: bool = True) -> bool:
    if value is None or not value.strip():
        return default

    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_port(value: str | None) -> int:
    raw_value = (value or "587").strip()
    try:
        port = int(raw_value)
    except ValueError as exc:
        raise GmailConfigurationError("GMAIL_SMTP_PORT must be a valid integer.") from exc

    if port <= 0:
        raise GmailConfigurationError("GMAIL_SMTP_PORT must be greater than 0.")

    return port


def get_gmail_settings() -> GmailSettings:
    username = _first_configured("GMAIL_SMTP_USERNAME", "GMAIL_SENDER_EMAIL")
    app_password = _first_configured("GMAIL_SMTP_APP_PASSWORD", "GMAIL_APP_PASSWORD")
    sender_email = _first_configured("GMAIL_SENDER_EMAIL", "GMAIL_SMTP_USERNAME")

    missing = []
    if not username:
        missing.append("GMAIL_SMTP_USERNAME")
    if not app_password:
        missing.append("GMAIL_SMTP_APP_PASSWORD")
    if not sender_email:
        missing.append("GMAIL_SENDER_EMAIL")

    if missing:
        raise GmailConfigurationError(
            "Missing Gmail SMTP environment variables: "
            + ", ".join(missing)
            + ". Use a Gmail App Password, not your normal Gmail password."
        )

    return GmailSettings(
        smtp_host=os.getenv("GMAIL_SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com",
        smtp_port=_parse_port(os.getenv("GMAIL_SMTP_PORT")),
        username=username,
        app_password=app_password,
        sender_email=sender_email,
        sender_name=os.getenv("GMAIL_SENDER_NAME", "TradingBox").strip() or "TradingBox",
        use_tls=_parse_bool(os.getenv("GMAIL_SMTP_USE_TLS"), default=True),
    )


def _build_message(recipient: str, subject: str, body: str, settings: GmailSettings) -> EmailMessage:
    message = EmailMessage()
    message["To"] = recipient
    message["From"] = formataddr((settings.sender_name, settings.sender_email))
    message["Subject"] = subject
    message.set_content(body)
    return message


def send_gmail_message(recipient: str, subject: str, body: str) -> dict[str, Any]:
    settings = get_gmail_settings()
    message = _build_message(
        recipient=recipient,
        subject=subject,
        body=body,
        settings=settings,
    )

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as server:
            server.ehlo()
            if settings.use_tls:
                server.starttls()
                server.ehlo()
            server.login(settings.username, settings.app_password)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise GmailConfigurationError(
            "Gmail SMTP authentication failed. Check GMAIL_SMTP_USERNAME and "
            "GMAIL_SMTP_APP_PASSWORD. Gmail requires an App Password when 2-Step Verification is enabled."
        ) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise GmailSendError(f"Gmail SMTP send failed: {exc}") from exc

    return {
        "id": None,
        "threadId": None,
        "provider": "gmail_smtp",
        "sender": settings.sender_email,
    }