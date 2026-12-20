"""Password reset (Story 73: AB#217 send a one-time link, AB#219 set a new password).

The link itself is Supabase Auth's recovery link: single use and with an expiry
time (Supabase -> Authentication -> settings). This module holds the rules:
- the request answer never reveals whether an email is registered;
- the new password follows the same policy as registration (Adi, AB#220).
"""
import re


class ResetUnavailable(Exception):
    pass


class TooManyRequests(Exception):
    pass


class InvalidResetLink(Exception):
    pass


class PasswordRejected(Exception):
    pass


EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
PASSWORD_HINT = "הסיסמה חייבת להכיל לפחות 8 תווים, אותיות ומספרים"


def valid_password(password: str) -> bool:
    # Same rule as registration_service.register (Adi, AB#220) - keep them identical.
    return (8 <= len(password) <= 1024 and any(c.isalpha() for c in password)
            and any(c.isdecimal() for c in password))


def request_reset(email: str, repository) -> None:
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL_RE.fullmatch(email):
        raise PasswordRejected("יש להזין כתובת אימייל תקינה")
    repository.send_recovery(email)


def complete_reset(access_token: str, password: str, repository) -> None:
    if not access_token:
        raise InvalidResetLink()
    if not valid_password(password):
        raise PasswordRejected(PASSWORD_HINT)
    repository.update_password(access_token, password)
