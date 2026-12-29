"""SMTP adapter. No OTP or credentials in logs or HTTP responses."""
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path


class MailUnavailable(Exception):
    pass


class SMTPMailer:
    def send(self, email, code):
        try:
            host = os.environ['CORE_OTP_SMTP_HOST']
            port = int(os.environ.get('CORE_OTP_SMTP_PORT', '465'))
            username = os.environ['CORE_OTP_SMTP_USERNAME']
            password = Path(os.environ['CORE_OTP_SMTP_PASSWORD_FILE']).read_text().rstrip('\r\n')
            sender = os.environ['CORE_OTP_SMTP_FROM']
            message = EmailMessage()
            message['From'], message['To'], message['Subject'] = sender, email, 'Moodle verification code'
            message.set_content(f'קוד האימות שלך: {code}\nיש להזין את הקוד לפני פקיעת תוקף האימות. אין להעבירו לאף אדם אחר.')
            mode = os.getenv('CORE_OTP_SMTP_MODE', 'ssl').lower()
            context = ssl.create_default_context()

            if mode == 'ssl':
                client = smtplib.SMTP_SSL(
                    host, port, timeout=5, context=context
                )
            elif mode == 'starttls':
                client = smtplib.SMTP(host, port, timeout=5)
            else:
                raise MailUnavailable()

            with client as smtp:
                if mode == 'starttls':
                    smtp.ehlo()
                    smtp.starttls(context=context)
                    smtp.ehlo()

                smtp.login(username, password)
                if smtp.send_message(message):
                    raise MailUnavailable()
        except (OSError, ValueError, KeyError, smtplib.SMTPException):
            raise MailUnavailable() from None
