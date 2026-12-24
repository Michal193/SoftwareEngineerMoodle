"""Create an imported user through Supabase Auth, without a password (AB#212, contract sections 5-6).

No service_role key (team rule, docs/auth-contract.md): the account is created
with Supabase's public email-link endpoint (POST /auth/v1/otp, create_user=true),
the same public key that self-registration (AB#218) uses. Supabase emails a
one-time link; the user opens it and chooses a password on the password screen
(AB#219). Adi's trigger on auth.users builds the profiles row from the metadata
(first_name, last_name, national_id) with role=student.

The trusted admin store (server-only database connection) is used to:
- check before sending that the email and national ID are not taken (the public
  endpoint would just send a login link to an existing user, never an error);
- find the new user's id and set lecturer / teaching_assistant afterwards.
"""
import os

import httpx

from app.data.supabase_client import SupabaseNotConfigured, _config
from app.services.user_admin import AccountUnavailable


class SupabaseUserProvisioner:
    def __init__(self, store, redirect_to: str | None = None):
        self.store = store            # PostgresAdminStore (trusted)
        self.redirect_to = redirect_to or os.getenv("AUTH_REDIRECT_URL", "http://localhost:3000/")

    def create_user(self, row: dict) -> tuple[str, str]:
        if self.store.email_exists(row["email"]):
            return "email_exists", ""
        if self.store.national_id_exists(row["national_id"]):
            return "national_id_exists", ""
        try:
            url, key = _config()
            response = httpx.post(
                f"{url}/auth/v1/otp",
                params={"redirect_to": self.redirect_to},
                headers={"apikey": key},
                json={"email": row["email"], "create_user": True,
                      "data": {"first_name": row["first_name"], "last_name": row["last_name"],
                               "national_id": row["national_id"]}},
                timeout=10,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise AccountUnavailable() from None
        if response.status_code == 429:
            return "invalid", "נשלחו יותר מדי מיילים. לנסות שוב מאוחר יותר"
        if not response.is_success:
            # The profiles trigger fails on a national ID that was added in the meantime.
            if self.store.national_id_exists(row["national_id"]):
                return "national_id_exists", ""
            return "invalid", "יצירת החשבון נכשלה"
        user_id = self.store.user_id_by_email(row["email"])
        if user_id is None:
            return "invalid", "החשבון לא נמצא אחרי היצירה"
        # OTP also succeeds for an existing email: a signup can race the pre-check.
        # Bind the returned profile to the CSV identity before granting a staff role.
        # get_user locks the row until this transaction commits.
        profile = self.store.get_user(user_id)
        if (profile is None
                or profile.get("email", "").lower() != row["email"].lower()
                or profile.get("national_id") != row["national_id"]
                or profile.get("role") != "student"
                or profile.get("status") != "active"):
            return "invalid", "לא ניתן לאמת שהחשבון שנוצר תואם לשורת הייבוא"
        if row["role"] != "student":
            self.store.set_role(user_id, row["role"])
        return "created", ""
