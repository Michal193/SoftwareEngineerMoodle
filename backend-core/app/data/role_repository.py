"""Data layer for user roles (#237, #240). Supabase access only - no business logic here.

The role lives in public.profiles (migration 004, owned by the team) - we never create
a second roles table."""
from uuid import UUID
import httpx
from app.data import http_client, supabase_client as db

PROFILES = "profiles"


class InvalidAccessToken(Exception):
    """Supabase rejected the user's access_token (expired / malformed / wrong project)."""


def fetch_profile_rows(access_token: str, user_id: str) -> list:
    """Return the caller's own profiles row (role + status), or [] if there is none.

    The request runs with the user's own access_token, so RLS (profiles_read_own) lets
    her/him read only her/his own row; the id filter is an extra, explicit constraint."""
    try:
        uid = str(UUID(user_id))
    except (ValueError, AttributeError, TypeError):
        raise InvalidAccessToken("Invalid user id") from None
    # Same request db.select() makes, but on the shared pooled client (#258): a new client per
    # call cost ~325 ms of SSL setup on a development machine, and this is on every request's path.
    url, key = db._config()
    try:
        response = http_client.get(f"{url}/rest/v1/{PROFILES}?select=role,status&id=eq.{uid}&limit=1",
                                   headers=db._headers(key, access_token), timeout=10)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise InvalidAccessToken("Invalid or expired access token") from e
        raise
