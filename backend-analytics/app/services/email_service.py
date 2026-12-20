"""Business logic layer for outbound email notifications (no HTTP or direct smtplib calls)."""
import html
from pathlib import Path
import re
from urllib.parse import urlsplit

from app.data import smtp_client

MAX_EMAIL_LENGTH = 254
MAX_SUBJECT_LENGTH = 200
MAX_BODY_LENGTH = 20000
MAX_HTML_BODY_LENGTH = 100000
MAX_TEMPLATE_FIELD_LENGTH = 200
MAX_URL_LENGTH = 2000
DEFAULT_STUDENT_GREETING = "סטודנט/ית"

REMINDER_TEMPLATE_PATH = (
    Path(__file__).resolve().parent.parent / "templates" / "assignment_reminder_email.html"
)

_EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)
_PLACEHOLDER_PATTERN = re.compile(
    r"\{\{(student_name|course_name|assignment_title|due_date|submission_url)\}\}"
)


def _reject_header_injection(value: str, field_name: str) -> None:
    if "\r" in value or "\n" in value:
        raise ValueError(f"{field_name} must not contain newline characters")


def _validate_required_field(value: str, field_name: str, max_length: int = MAX_TEMPLATE_FIELD_LENGTH) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    _reject_header_injection(value, field_name)
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} must not exceed {max_length} characters")
    return cleaned


def _validate_submission_url(submission_url: str) -> str:
    if not isinstance(submission_url, str):
        raise ValueError("Submission URL must be a string")
    _reject_header_injection(submission_url, "Submission URL")
    cleaned = submission_url.strip()
    if not cleaned or len(cleaned) > MAX_URL_LENGTH or any(ch.isspace() for ch in cleaned):
        raise ValueError("Submission URL must be a valid http(s) URL without whitespace")

    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise ValueError("Submission URL must use http:// or https:// with a valid hostname")
    return cleaned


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


def render_assignment_reminder_email(
    student_name: str | None,
    course_name: str,
    assignment_title: str,
    due_date: str,
    submission_url: str,
) -> tuple[str, str]:
    """Validate reminder parameters and render (plain_text_body, escaped_html_body)."""
    if student_name is None:
        cleaned_student = DEFAULT_STUDENT_GREETING
    elif not isinstance(student_name, str):
        raise ValueError("Student name must be a string")
    else:
        _reject_header_injection(student_name, "Student name")
        cleaned_student = student_name.strip() or DEFAULT_STUDENT_GREETING
        if len(cleaned_student) > 120:
            raise ValueError("Student name must not exceed 120 characters")

    cleaned_course = _validate_required_field(course_name, "Course name")
    cleaned_assignment = _validate_required_field(assignment_title, "Assignment title")
    cleaned_due_date = _validate_required_field(due_date, "Due date", max_length=100)
    cleaned_url = _validate_submission_url(submission_url)

    template = REMINDER_TEMPLATE_PATH.read_text(encoding="utf-8")
    escaped_values = {
        "student_name": html.escape(cleaned_student, quote=True),
        "course_name": html.escape(cleaned_course, quote=True),
        "assignment_title": html.escape(cleaned_assignment, quote=True),
        "due_date": html.escape(cleaned_due_date, quote=True),
        "submission_url": html.escape(cleaned_url, quote=True),
    }
    html_body = _PLACEHOLDER_PATTERN.sub(lambda m: escaped_values[m.group(1)], template)

    plain_text_body = (
        f"שלום {cleaned_student},\n\n"
        f"זוהי תזכורת אוטומטית ממערכת Moodle LMS לגבי מועד הגשת המטלה הקרב:\n"
        f"קורס: {cleaned_course}\n"
        f"מטלה: {cleaned_assignment}\n"
        f"מועד הגשה: {cleaned_due_date}\n\n"
        f"מעבר למסך הגשת המטלה:\n{cleaned_url}\n\n"
        f"הודעה זו נשלחה באופן אוטומטי ממערכת Moodle LMS."
    )

    return plain_text_body, html_body


def send_assignment_reminder_email(
    to_email: str,
    student_name: str | None,
    course_name: str,
    assignment_title: str,
    due_date: str,
    submission_url: str,
) -> dict:
    """Render and send a localized Hebrew assignment deadline reminder email via SMTP."""
    plain_text_body, html_body = render_assignment_reminder_email(
        student_name=student_name,
        course_name=course_name,
        assignment_title=assignment_title,
        due_date=due_date,
        submission_url=submission_url,
    )
    subject = f"תזכורת להגשת מטלה: {assignment_title.strip()}"
    return send_plain_text_email(
        to_email=to_email,
        subject=subject,
        body=plain_text_body,
        html_body=html_body,
    )
