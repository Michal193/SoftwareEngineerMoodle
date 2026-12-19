import smtplib
from unittest.mock import MagicMock

import pytest

from app.data import smtp_client
from app.data.smtp_client import SMTPDeliveryError, SMTPNotConfigured
from app.services import email_service


def _configure_valid_smtp(monkeypatch, **overrides):
    defaults = {
        "SMTP_HOST": "smtp.sendgrid.net",
        "SMTP_PORT": "587",
        "SMTP_USERNAME": "apikey",
        "SMTP_PASSWORD": "super-secret-smtp-password",
        "SMTP_FROM_EMAIL": "notifications@jct-moodle.ac.il",
        "SMTP_USE_TLS": "true",
    }
    defaults.update(overrides)
    for key, val in defaults.items():
        if val is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, val)


def test_send_plain_text_email_success_with_starttls_and_hebrew_utf8(monkeypatch):
    _configure_valid_smtp(monkeypatch)
    fake_server = MagicMock()
    smtp_ctor = MagicMock()
    smtp_ctor.return_value.__enter__.return_value = fake_server
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    result = email_service.send_plain_text_email(
        to_email="  student@jct.ac.il  ",
        subject="  ציון חדש במטלה 1  ",
        body="שלום! הציון שלך במטלה 1 הוא 98.",
    )

    assert result == {
        "sent": True,
        "recipient": "student@jct.ac.il",
        "subject": "ציון חדש במטלה 1",
    }
    smtp_ctor.assert_called_once_with("smtp.sendgrid.net", 587, timeout=10)
    fake_server.ehlo.assert_called()
    fake_server.starttls.assert_called_once()
    assert fake_server.starttls.call_args.kwargs["context"] is not None
    fake_server.login.assert_called_once_with("apikey", "super-secret-smtp-password")
    fake_server.send_message.assert_called_once()

    sent_msg = fake_server.send_message.call_args.args[0]
    assert sent_msg["From"] == "notifications@jct-moodle.ac.il"
    assert sent_msg["To"] == "student@jct.ac.il"
    assert sent_msg["Subject"] == "ציון חדש במטלה 1"
    assert not sent_msg.is_multipart()
    assert "98" in sent_msg.get_content()


def test_send_email_over_smtp_ssl_port_465(monkeypatch):
    _configure_valid_smtp(monkeypatch, SMTP_PORT="465")
    fake_server = MagicMock()
    ssl_ctor = MagicMock()
    ssl_ctor.return_value.__enter__.return_value = fake_server
    monkeypatch.setattr(smtp_client.smtplib, "SMTP_SSL", ssl_ctor)

    result = email_service.send_plain_text_email(
        to_email="student@jct.ac.il",
        subject="SSL Check",
        body="Body over 465",
    )

    assert result["sent"] is True
    ssl_ctor.assert_called_once()
    assert ssl_ctor.call_args.args == ("smtp.sendgrid.net", 465)
    assert ssl_ctor.call_args.kwargs["timeout"] == 10
    assert ssl_ctor.call_args.kwargs["context"] is not None
    fake_server.login.assert_called_once_with("apikey", "super-secret-smtp-password")
    fake_server.send_message.assert_called_once()


def test_send_email_with_optional_html_body_attaches_multipart_alternative(monkeypatch):
    _configure_valid_smtp(monkeypatch)
    fake_server = MagicMock()
    smtp_ctor = MagicMock()
    smtp_ctor.return_value.__enter__.return_value = fake_server
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    result = email_service.send_plain_text_email(
        to_email="student@jct.ac.il",
        subject="פורסם ציון חדש",
        body="הציון שלך הוא 100.",
        html_body="<p>הציון שלך הוא <strong>100</strong>.</p>",
    )

    assert result["sent"] is True
    sent_msg = fake_server.send_message.call_args.args[0]
    assert sent_msg.is_multipart()
    assert sent_msg.get_content_type() == "multipart/alternative"

    plain_part = sent_msg.get_body(preferencelist=("plain",))
    html_part = sent_msg.get_body(preferencelist=("html",))
    assert "100" in plain_part.get_content()
    assert "<strong>100</strong>" in html_part.get_content()


@pytest.mark.parametrize(
    "env_override",
    [
        {"SMTP_HOST": None},
        {"SMTP_HOST": "   "},
        {"SMTP_HOST": "smtp.example.com"},
        {"SMTP_USERNAME": None},
        {"SMTP_USERNAME": "your_smtp_username_here"},
        {"SMTP_PASSWORD": None},
        {"SMTP_PASSWORD": ""},
        {"SMTP_PASSWORD": "your_smtp_password_here"},
        {"SMTP_FROM_EMAIL": None},
        {"SMTP_FROM_EMAIL": "your_sender_email_here"},
        {"SMTP_FROM_EMAIL": "noreply@example.com"},
        {"SMTP_PORT": ""},
        {"SMTP_PORT": "not-a-port"},
        {"SMTP_PORT": "0"},
        {"SMTP_PORT": "65536"},
        {"SMTP_USE_TLS": "invalid-bool"},
    ],
)
def test_missing_placeholder_or_invalid_smtp_config_raises_smtp_not_configured(
    monkeypatch, env_override
):
    _configure_valid_smtp(monkeypatch, **env_override)
    smtp_ctor = MagicMock()
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    with pytest.raises(SMTPNotConfigured):
        email_service.send_plain_text_email(
            to_email="student@jct.ac.il",
            subject="Test",
            body="Hello",
        )

    smtp_ctor.assert_not_called()


@pytest.mark.parametrize(
    "bad_to,bad_subject,bad_body",
    [
        ("", "Valid subject", "Valid body"),
        ("not-an-email", "Valid subject", "Valid body"),
        ("student@localhost", "Valid subject", "Valid body"),
        ("student @jct.ac.il", "Valid subject", "Valid body"),
        ("a" * 250 + "@jct.ac.il", "Valid subject", "Valid body"),
        ("student@jct.ac.il", "", "Valid body"),
        ("student@jct.ac.il", "   ", "Valid body"),
        ("student@jct.ac.il", "x" * 201, "Valid body"),
        ("student@jct.ac.il", "Valid subject", ""),
        ("student@jct.ac.il", "Valid subject", "   \n\t "),
        ("student@jct.ac.il", "Valid subject", "x" * 20001),
        # SMTP header injection attempts
        ("student@jct.ac.il\r\nBcc: attacker@evil.org", "Valid subject", "Valid body"),
        ("student@jct.ac.il\nCc: attacker@evil.org", "Valid subject", "Valid body"),
        ("student@jct.ac.il", "Subject\r\nBcc: attacker@evil.org", "Valid body"),
        ("student@jct.ac.il", "Subject\nInjected-Header: true", "Valid body"),
    ],
)
def test_validation_and_header_injection_fail_before_smtplib(
    monkeypatch, bad_to, bad_subject, bad_body
):
    _configure_valid_smtp(monkeypatch)
    smtp_ctor = MagicMock()
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    with pytest.raises(ValueError):
        email_service.send_plain_text_email(
            to_email=bad_to,
            subject=bad_subject,
            body=bad_body,
        )

    smtp_ctor.assert_not_called()


def test_blank_html_body_raises_value_error_before_smtplib(monkeypatch):
    _configure_valid_smtp(monkeypatch)
    smtp_ctor = MagicMock()
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    with pytest.raises(ValueError):
        email_service.send_plain_text_email(
            to_email="student@jct.ac.il",
            subject="Valid",
            body="Valid",
            html_body="   ",
        )

    smtp_ctor.assert_not_called()


@pytest.mark.parametrize(
    "upstream_exc",
    [
        smtplib.SMTPAuthenticationError(535, b"Auth failed for super-secret-smtp-password"),
        OSError("Connection refused while using super-secret-smtp-password"),
    ],
)
def test_smtp_or_network_error_raises_sanitized_delivery_error(monkeypatch, upstream_exc):
    _configure_valid_smtp(monkeypatch)
    fake_server = MagicMock()
    fake_server.login.side_effect = upstream_exc
    smtp_ctor = MagicMock()
    smtp_ctor.return_value.__enter__.return_value = fake_server
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    with pytest.raises(SMTPDeliveryError) as exc_info:
        email_service.send_plain_text_email(
            to_email="student@jct.ac.il",
            subject="Grade Published",
            body="Your grade is 95.",
        )

    message = str(exc_info.value)
    assert message == "Failed to send email via SMTP"
    assert "super-secret-smtp-password" not in message
    assert "apikey" not in message
