from unittest.mock import MagicMock

import pytest

from app.data import smtp_client
from app.services import email_service


def _configure_valid_smtp(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.sendgrid.net")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "apikey")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secret-smtp-password")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "notifications@jct-moodle.ac.il")
    monkeypatch.setenv("SMTP_USE_TLS", "true")


def test_template_file_exists_and_renders_responsive_rtl_html():
    assert email_service.REMINDER_TEMPLATE_PATH.is_file()

    plain_text, html_body = email_service.render_assignment_reminder_email(
        student_name="מיכל יעיש",
        course_name="הנדסת תוכנה",
        assignment_title="מטלה 3 - התראות",
        due_date="20/12/2026 23:59",
        submission_url="https://moodle.jct.ac.il/courses/cs101/assignments/hw3/submit",
    )

    assert 'lang="he"' in html_body
    assert 'dir="rtl"' in html_body
    assert "@media only screen and (max-width: 600px)" in html_body
    assert "Moodle LMS" in html_body
    assert "שלום מיכל יעיש," in html_body
    assert "הנדסת תוכנה" in html_body
    assert "מטלה 3 - התראות" in html_body
    assert "20/12/2026 23:59" in html_body
    assert 'href="https://moodle.jct.ac.il/courses/cs101/assignments/hw3/submit"' in html_body
    assert "{{" not in html_body

    assert "שלום מיכל יעיש," in plain_text
    assert "הנדסת תוכנה" in plain_text
    assert "מטלה 3 - התראות" in plain_text
    assert "20/12/2026 23:59" in plain_text
    assert "https://moodle.jct.ac.il/courses/cs101/assignments/hw3/submit" in plain_text


@pytest.mark.parametrize("blank_name", [None, "", "   "])
def test_student_name_defaults_to_hebrew_greeting_when_missing_or_blank(blank_name):
    plain_text, html_body = email_service.render_assignment_reminder_email(
        student_name=blank_name,
        course_name="אלגוריתמים",
        assignment_title="תרגיל 2",
        due_date="25/12/2026",
        submission_url="https://moodle.jct.ac.il/assignments/2",
    )

    assert "שלום סטודנט/ית," in html_body
    assert "שלום סטודנט/ית," in plain_text


@pytest.mark.parametrize(
    "field_name,payload_value",
    [
        ("student_name", '<script>alert("xss")</script>'),
        ("course_name", '" onclick="evil()'),
        ("assignment_title", '<img src=x onerror="steal()">'),
        ("due_date", '<b>Tomorrow</b> & "soon"'),
    ],
)
def test_xss_and_html_injection_are_escaped_in_rendered_html(field_name, payload_value):
    kwargs = {
        "student_name": "תלמידה",
        "course_name": "מערכות הפעלה",
        "assignment_title": "מטלה 1",
        "due_date": "31/12/2026",
        "submission_url": "https://moodle.jct.ac.il/courses/os/assignments/1",
    }
    kwargs[field_name] = payload_value

    _, html_body = email_service.render_assignment_reminder_email(**kwargs)

    assert "<script>" not in html_body
    assert "<img " not in html_body
    assert '" onclick="evil()' not in html_body
    assert "<b>Tomorrow</b>" not in html_body


def test_single_pass_placeholder_substitution_prevents_double_expansion():
    _, html_body = email_service.render_assignment_reminder_email(
        student_name="{{course_name}}",
        course_name="סייבר",
        assignment_title="מטלה 4",
        due_date="01/01/2027",
        submission_url="https://moodle.jct.ac.il/courses/cyber/4",
    )

    assert "שלום {{course_name}}," in html_body


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "",
        "   ",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "ftp://moodle.jct.ac.il/hw1",
        "/courses/cs101/assignments/hw1",
        "https:///missing-host",
        "https://moodle.jct.ac.il/path with spaces",
        "https://moodle.jct.ac.il/hw1\r\nBcc: attacker@evil.com",
        "https://moodle.jct.ac.il/hw1\nSet-Cookie: bad=1",
    ],
)
def test_unsafe_or_malformed_submission_url_raises_value_error_before_smtplib(
    monkeypatch, unsafe_url
):
    _configure_valid_smtp(monkeypatch)
    smtp_ctor = MagicMock()
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    with pytest.raises(ValueError):
        email_service.send_assignment_reminder_email(
            to_email="student@jct.ac.il",
            student_name="נועה",
            course_name="הנדסת תוכנה",
            assignment_title="מטלה 1",
            due_date="22/12/2026",
            submission_url=unsafe_url,
        )

    smtp_ctor.assert_not_called()


@pytest.mark.parametrize(
    "bad_course,bad_title,bad_due",
    [
        ("", "מטלה 1", "22/12/2026"),
        ("   ", "מטלה 1", "22/12/2026"),
        ("הנדסת תוכנה", "", "22/12/2026"),
        ("הנדסת תוכנה", "   ", "22/12/2026"),
        ("הנדסת תוכנה", "מטלה 1", ""),
        ("הנדסת תוכנה", "מטלה 1", "   "),
        ("קורס\r\nBcc:evil@evil.com", "מטלה 1", "22/12/2026"),
        ("הנדסת תוכנה", "מטלה\nInjected: yes", "22/12/2026"),
    ],
)
def test_missing_or_invalid_required_fields_raise_value_error_before_smtplib(
    monkeypatch, bad_course, bad_title, bad_due
):
    _configure_valid_smtp(monkeypatch)
    smtp_ctor = MagicMock()
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    with pytest.raises(ValueError):
        email_service.send_assignment_reminder_email(
            to_email="student@jct.ac.il",
            student_name="נועה",
            course_name=bad_course,
            assignment_title=bad_title,
            due_date=bad_due,
            submission_url="https://moodle.jct.ac.il/courses/cs101/assignments/1",
        )

    smtp_ctor.assert_not_called()


def test_send_assignment_reminder_email_sends_multipart_alternative_via_smtp(monkeypatch):
    _configure_valid_smtp(monkeypatch)
    fake_server = MagicMock()
    smtp_ctor = MagicMock()
    smtp_ctor.return_value.__enter__.return_value = fake_server
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    result = email_service.send_assignment_reminder_email(
        to_email="student@jct.ac.il",
        student_name="דנה",
        course_name="תכנות מונחה עצמים",
        assignment_title="פרויקט סיום",
        due_date="30/12/2026 23:59",
        submission_url="https://moodle.jct.ac.il/courses/oop/assignments/final/submit",
    )

    assert result == {
        "sent": True,
        "recipient": "student@jct.ac.il",
        "subject": "תזכורת להגשת מטלה: פרויקט סיום",
    }

    smtp_ctor.assert_called_once_with("smtp.sendgrid.net", 587, timeout=10)
    fake_server.starttls.assert_called_once()
    fake_server.login.assert_called_once_with("apikey", "super-secret-smtp-password")
    fake_server.send_message.assert_called_once()

    sent_msg = fake_server.send_message.call_args.args[0]
    assert sent_msg["To"] == "student@jct.ac.il"
    assert sent_msg["Subject"] == "תזכורת להגשת מטלה: פרויקט סיום"
    assert sent_msg.is_multipart()
    assert sent_msg.get_content_type() == "multipart/alternative"

    plain_part = sent_msg.get_body(preferencelist=("plain",)).get_content()
    html_part = sent_msg.get_body(preferencelist=("html",)).get_content()

    assert "דנה" in plain_part
    assert "תכנות מונחה עצמים" in plain_part
    assert "https://moodle.jct.ac.il/courses/oop/assignments/final/submit" in plain_part

    assert 'dir="rtl"' in html_part
    assert "Moodle LMS" in html_part
    assert "פרויקט סיום" in html_part
    assert "30/12/2026 23:59" in html_part
    assert 'href="https://moodle.jct.ac.il/courses/oop/assignments/final/submit"' in html_part
