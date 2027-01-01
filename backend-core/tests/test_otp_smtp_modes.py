import smtplib
from unittest.mock import patch

import pytest

from app.data.email_otp_mailer import SMTPMailer, MailUnavailable


@pytest.fixture
def smtp_config(monkeypatch, tmp_path):
    password = tmp_path / "smtp-password"
    password.write_text("test-password")

    settings = {
        "CORE_OTP_SMTP_HOST": "smtp.example.test",
        "CORE_OTP_SMTP_PORT": "587",
        "CORE_OTP_SMTP_USERNAME": "test-user",
        "CORE_OTP_SMTP_PASSWORD_FILE": str(password),
        "CORE_OTP_SMTP_FROM": "sender@example.test",
        "CORE_OTP_SMTP_MODE": "starttls",
    }

    for key, value in settings.items():
        monkeypatch.setenv(key, value)


def test_starttls_before_login(smtp_config):
    with patch("app.data.email_otp_mailer.smtplib.SMTP") as client:
        smtp = client.return_value.__enter__.return_value
        smtp.send_message.return_value = {}

        SMTPMailer().send("recipient@example.test", "123456")

        names = [call[0] for call in smtp.method_calls]
        assert names == [
            "ehlo", "starttls", "ehlo", "login", "send_message"
        ]


def test_tls_failure_prevents_sending(smtp_config):
    with patch("app.data.email_otp_mailer.smtplib.SMTP") as client:
        smtp = client.return_value.__enter__.return_value
        smtp.starttls.side_effect = smtplib.SMTPException()

        with pytest.raises(MailUnavailable):
            SMTPMailer().send("recipient@example.test", "123456")

        smtp.login.assert_not_called()
        smtp.send_message.assert_not_called()


def test_ssl_still_supported(smtp_config, monkeypatch):
    monkeypatch.setenv("CORE_OTP_SMTP_MODE", "ssl")
    monkeypatch.setenv("CORE_OTP_SMTP_PORT", "465")

    with patch("app.data.email_otp_mailer.smtplib.SMTP_SSL") as client:
        smtp = client.return_value.__enter__.return_value
        smtp.send_message.return_value = {}

        SMTPMailer().send("recipient@example.test", "123456")

        smtp.login.assert_called_once()
        smtp.send_message.assert_called_once()
        smtp.starttls.assert_not_called()


def test_invalid_mode_rejected(smtp_config, monkeypatch):
    monkeypatch.setenv("CORE_OTP_SMTP_MODE", "plain")

    with pytest.raises(MailUnavailable):
        SMTPMailer().send("recipient@example.test", "123456")
