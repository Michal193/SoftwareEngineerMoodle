"""Data / external transport layer: SMTP email delivery using Python stdlib.

Credentials come exclusively from environment variables (.env) and must never
be hardcoded or included in error messages.
"""
from email.message import EmailMessage
import os
import smtplib
import ssl

SMTP_TIMEOUT_SECONDS = 10
_PLACEHOLDER_MARKERS = ("your_", "example.com")


class SMTPNotConfigured(Exception):
    pass


class SMTPDeliveryError(Exception):
    pass


def _is_missing_or_placeholder(value: str) -> bool:
    cleaned = value.strip()
    if not cleaned:
        return True
    lowered = cleaned.lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def _parse_bool(raw: str) -> bool:
    lowered = raw.strip().lower()
    if lowered in ("true", "1", "yes"):
        return True
    if lowered in ("false", "0", "no"):
        return False
    raise SMTPNotConfigured("SMTP_USE_TLS must be a boolean ('true' or 'false')")


def _smtp_config() -> dict:
    host = os.getenv("SMTP_HOST", "").strip()
    port_raw = os.getenv("SMTP_PORT", "587").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    from_email = os.getenv("SMTP_FROM_EMAIL", "").strip()
    use_tls_raw = os.getenv("SMTP_USE_TLS", "true")

    if (
        _is_missing_or_placeholder(host)
        or _is_missing_or_placeholder(username)
        or _is_missing_or_placeholder(password)
        or _is_missing_or_placeholder(from_email)
    ):
        raise SMTPNotConfigured(
            "SMTP configuration is missing or still uses placeholder values in environment variables"
        )

    try:
        port = int(port_raw)
    except ValueError as exc:
        raise SMTPNotConfigured("SMTP_PORT must be an integer between 1 and 65535") from exc

    if not (1 <= port <= 65535):
        raise SMTPNotConfigured("SMTP_PORT must be an integer between 1 and 65535")

    use_tls = _parse_bool(use_tls_raw)

    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "from_email": from_email,
        "use_tls": use_tls,
    }


def send_email_message(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> None:
    """Build and transmit an email message over TLS-protected SMTP."""
    cfg = _smtp_config()

    msg = EmailMessage()
    msg["From"] = cfg["from_email"]
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(text_body, charset="utf-8")
    if html_body is not None:
        msg.add_alternative(html_body, subtype="html", charset="utf-8")

    context = ssl.create_default_context()

    try:
        if cfg["port"] == 465:
            with smtplib.SMTP_SSL(
                cfg["host"],
                cfg["port"],
                timeout=SMTP_TIMEOUT_SECONDS,
                context=context,
            ) as server:
                server.login(cfg["username"], cfg["password"])
                server.send_message(msg)
        else:
            with smtplib.SMTP(
                cfg["host"],
                cfg["port"],
                timeout=SMTP_TIMEOUT_SECONDS,
            ) as server:
                server.ehlo()
                if cfg["use_tls"]:
                    server.starttls(context=context)
                    server.ehlo()
                server.login(cfg["username"], cfg["password"])
                server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise SMTPDeliveryError("Failed to send email via SMTP") from exc
