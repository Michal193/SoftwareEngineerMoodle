"""Validate bearer tokens with Supabase Auth; never trust decoded JWT claims alone."""
import os
import httpx
from app.data.supabase_client import _config, SupabaseNotConfigured


class InvalidSession(Exception):
    pass


class IdentityUnavailable(Exception):
    pass


class SupabaseIdentityRepository:
    def __init__(self, require_assurance=None):
        self.require_assurance = (os.getenv("CORE_EMAIL_2FA_ENABLED") == "true"
                                  if require_assurance is None else require_assurance)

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
        if self.require_assurance:
            try:
                assurance = httpx.post(f"{url}/rest/v1/rpc/core_session_allowed", json={},
                                       headers={"apikey": key, "Authorization": f"Bearer {token}"}, timeout=5)
                if assurance.status_code in (401, 403):
                    raise InvalidSession()
                if not assurance.is_success:
                    raise IdentityUnavailable()
                allowed = assurance.json()
            except (httpx.HTTPError, ValueError):
                raise IdentityUnavailable() from None
            if allowed is not True:
                raise InvalidSession()
        return {"id": user["id"]}
