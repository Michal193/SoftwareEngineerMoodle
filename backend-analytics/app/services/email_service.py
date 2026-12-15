"""Business logic layer for outbound email notifications (no HTTP or direct smtplib calls)."""
import re
from app.data import smtp_client

MAX_EMAIL_LENGTH = 254
MAX_SUBJECT_LENGTH = 200
MAX_BODY_LENGTH = 20000
MAX_HTML_BODY_LENGTH = 100000

_EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)


def _reject_header_injection(value: str, field_name: str) -> None:
    if "\r" in value or "\n" in value:
        raise ValueError(f"{field_name} must not contain newline characters")


def send_plain_text_email(
    to_email: str,
    subject: str,
    body: str,
    html_body: str | None = None,
) -> dict:
    """Validate email fields and deliver a plain-text (optionally multipart HTML) email."""
    if not isinstance(to_email, str):
        raise ValueError("Recipient email must be a string")
    _reject_header_injection(to_email, "Recipient email")
    cleaned_to = to_email.strip()
    if not cleaned_to or len(cleaned_to) > MAX_EMAIL_LENGTH or not _EMAIL_REGEX.match(cleaned_to):
        raise ValueError("Invalid recipient email address")

    if not isinstance(subject, str):
        raise ValueError("Email subject must be a string")
    _reject_header_injection(subject, "Email subject")
    cleaned_subject = subject.strip()
    if not cleaned_subject:
        raise ValueError("Email subject must not be empty")
    if len(cleaned_subject) > MAX_SUBJECT_LENGTH:
        raise ValueError(f"Email subject must not exceed {MAX_SUBJECT_LENGTH} characters")

    if not isinstance(body, str) or not body.strip():
        raise ValueError("Email body must not be empty")
    if len(body) > MAX_BODY_LENGTH:
        raise ValueError(f"Email body must not exceed {MAX_BODY_LENGTH} characters")

    if html_body is not None:
        if not isinstance(html_body, str) or not html_body.strip():
            raise ValueError("HTML body must not be empty when provided")
        if len(html_body) > MAX_HTML_BODY_LENGTH:
            raise ValueError(f"HTML body must not exceed {MAX_HTML_BODY_LENGTH} characters")

    smtp_client.send_email_message(
        to_email=cleaned_to,
        subject=cleaned_subject,
        text_body=body,
        html_body=html_body,
    )

    return {
        "sent": True,
        "recipient": cleaned_to,
        "subject": cleaned_subject,
    }
