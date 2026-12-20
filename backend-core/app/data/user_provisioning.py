"""Create an imported user through Supabase Auth by invitation (AB#212, contract section 5-6).

No password is set: Supabase emails an invitation link, and the user chooses a
password on the password screen (AB#219). Adi's trigger on auth.users creates
the profiles row from the metadata (first_name, last_name, national_id) with
role=student; other roles are set afterwards through the trusted admin store.

Inviting a user needs the Supabase service_role key. It is read only here, on
the server: /run/secrets/supabase_service_role_key or SUPABASE_SERVICE_ROLE_KEY
exported in the terminal that starts backend-core. Never in .env.example, the
frontend or Git. Coordinate with Adi before using it in the shared project.
"""
import os
from pathlib import Path

import httpx

from app.data.supabase_client import SupabaseNotConfigured, _config
from app.services.user_admin import AccountUnavailable

SERVICE_KEY_SECRET = Path("/run/secrets/supabase_service_role_key")


def _service_key() -> str:
    try:
        key = SERVICE_KEY_SECRET.read_text().strip()
    except FileNotFoundError:
        key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    if not key or "your_" in key:
        raise AccountUnavailable()
    return key


def is_configured() -> bool:
    try:
        _service_key()
        return True
    except AccountUnavailable:
        return False


class SupabaseUserProvisioner:
    def __init__(self, store, redirect_to: str | None = None):
        self.store = store            # PostgresAdminStore (trusted)
        self.redirect_to = redirect_to or os.getenv("AUTH_REDIRECT_URL", "http://localhost:3000/")

    def create_user(self, row: dict) -> tuple[str, str]:
        try:
            url, _ = _config()
            key = _service_key()
            response = httpx.post(
                f"{url}/auth/v1/invite",
                params={"redirect_to": self.redirect_to},
                headers={"apikey": key, "Authorization": f"Bearer {key}"},
                json={"email": row["email"],
                      "data": {"first_name": row["first_name"], "last_name": row["last_name"],
                               "national_id": row["national_id"]}},
                timeout=10,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise AccountUnavailable() from None
        if response.status_code == 429:
            return "invalid", "נשלחו יותר מדי הזמנות במייל. לנסות שוב מאוחר יותר"
        if response.status_code == 422 or "already" in response.text.lower():
            return "email_exists", ""
        if not response.is_success:
            # The profiles trigger fails on a national ID that was added in the meantime.
            if self.store.national_id_exists(row["national_id"]):
                return "national_id_exists", ""
            return "invalid", "יצירת החשבון נכשלה"
        user_id = (response.json() or {}).get("id")
        if row["role"] != "student":
            if not isinstance(user_id, str):
                return "invalid", "החשבון נוצר כסטודנט; יש לעדכן את התפקיד ידנית"
            self.store.set_role(user_id, row["role"])
        return "created", ""
