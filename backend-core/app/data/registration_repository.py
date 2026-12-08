"""Supabase Auth signup using the configured anon key, without role assignment."""
import httpx
from app.data.supabase_client import _config, SupabaseNotConfigured
from app.services.registration_service import EmailAlreadyRegistered, InvalidRegistration, RegistrationUnavailable


class SupabaseRegistrationRepository:
    def create_account(self, first_name: str, last_name: str, national_id: str, email: str, password: str) -> None:
        try:
            url, key = _config()
            response = httpx.post(
                f"{url}/auth/v1/signup",
                headers={"apikey": key, "Content-Type": "application/json"},
                json={"email": email, "password": password, "data": {"first_name": first_name, "last_name": last_name, "national_id": national_id}},
                timeout=10,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise RegistrationUnavailable() from None
        try:
            data = response.json()
        except ValueError:
            raise RegistrationUnavailable() from None
        if not isinstance(data, dict):
            raise RegistrationUnavailable()
        code = data.get("code") or data.get("error_code")
        if response.status_code in (400, 409, 422) and code in ("user_already_exists", "email_exists"):
            raise EmailAlreadyRegistered()
        if response.status_code in (400, 422) and code in ("weak_password", "email_address_invalid"):
            raise InvalidRegistration("פרטי ההרשמה אינם תקינים")
        if not response.is_success:
            raise RegistrationUnavailable()
        user = data.get("user", data)
        if not isinstance(user, dict) or not isinstance(user.get("id"), str) or not user["id"]:
            raise RegistrationUnavailable()
        # Supabase can signal an existing confirmed account with an empty identities list.
        if user.get("identities") == []:
            raise EmailAlreadyRegistered()
