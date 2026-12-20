"""Supabase Auth calls for the password reset (AB#217, AB#219). Only the public key.

- send_recovery: Supabase emails a one-time link that expires (Auth settings).
- update_password: called with the short-lived token from that link."""
import os

import httpx

from app.data.supabase_client import SupabaseNotConfigured, _config
from app.services.password_reset import (InvalidResetLink, PasswordRejected,
                                         ResetUnavailable, TooManyRequests)


class SupabasePasswordResetRepository:
    def __init__(self, redirect_to: str | None = None):
        self.redirect_to = redirect_to or os.getenv("AUTH_REDIRECT_URL", "http://localhost:3000/")

    def send_recovery(self, email: str) -> None:
        try:
            url, key = _config()
            response = httpx.post(f"{url}/auth/v1/recover", params={"redirect_to": self.redirect_to},
                                  headers={"apikey": key}, json={"email": email}, timeout=10)
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise ResetUnavailable() from None
        if response.status_code == 429:
            raise TooManyRequests()
        # Any other answer is treated the same, so the response never reveals
        # whether an account exists for this email.
        if response.status_code >= 500:
            raise ResetUnavailable()

    def update_password(self, access_token: str, password: str) -> None:
        try:
            url, key = _config()
            response = httpx.put(f"{url}/auth/v1/user",
                                 headers={"apikey": key, "Authorization": f"Bearer {access_token}"},
                                 json={"password": password}, timeout=10)
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise ResetUnavailable() from None
        if response.status_code in (401, 403):
            raise InvalidResetLink()
        if response.status_code == 422:
            code = ""
            try:
                code = (response.json() or {}).get("error_code", "")
            except ValueError:
                pass
            if code == "same_password":
                raise PasswordRejected("הסיסמה החדשה חייבת להיות שונה מהסיסמה הקודמת")
            raise PasswordRejected("הסיסמה לא עומדת במדיניות הסיסמאות")
        if not response.is_success:
            raise ResetUnavailable()
