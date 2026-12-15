"""Validate bearer tokens with Supabase Auth; never trust decoded JWT claims alone."""
import httpx
from app.data.supabase_client import _config, SupabaseNotConfigured


class InvalidSession(Exception):
    pass


class IdentityUnavailable(Exception):
    pass


class SupabaseIdentityRepository:
    def current_user(self, token: str) -> dict:
        try:
            url, key = _config()
            response = httpx.get(
                f"{url}/auth/v1/user",
                headers={"apikey": key, "Authorization": f"Bearer {token}"},
                timeout=5,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise IdentityUnavailable() from None
        if response.status_code in (401, 403):
            raise InvalidSession()
        if not response.is_success:
            raise IdentityUnavailable()
        try:
            user = response.json()
        except ValueError:
            raise IdentityUnavailable() from None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str) or not user["id"]:
            raise IdentityUnavailable()
        return {"id": user["id"]}
