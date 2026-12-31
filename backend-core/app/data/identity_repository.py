"""Validate bearer tokens with Supabase Auth; never trust decoded JWT claims alone.

#248: a token older than the maximum age (15 minutes) is rejected here, before any call.
#258: successful answers are cached for a few seconds (see session_cache.py for the rules)."""
import httpx
from app.data import http_client, token_age
from app.data.session_cache import session_cache
from app.data.supabase_client import _config, SupabaseNotConfigured


class InvalidSession(Exception):
    pass


class IdentityUnavailable(Exception):
    pass


class SupabaseIdentityRepository:
    def current_user(self, token: str) -> dict:
        if token_age.is_too_old(token):  # server-side expiry: no provider call, no cache
            raise InvalidSession()
        cached = session_cache.get(token)
        if cached is not None:
            return cached
        try:
            url, key = _config()
            response = http_client.get(
                f"{url}/auth/v1/user",
                headers={"apikey": key, "Authorization": f"Bearer {token}"},
                timeout=5,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise IdentityUnavailable() from None
        if response.status_code in (401, 403):
            session_cache.invalidate(token)
            raise InvalidSession()
        if not response.is_success:
            raise IdentityUnavailable()
        try:
            user = response.json()
        except ValueError:
            raise IdentityUnavailable() from None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str) or not user["id"]:
            raise IdentityUnavailable()
        result = {"id": user["id"]}
        session_cache.set(token, result, token_age.seconds_left(token))
        return result
