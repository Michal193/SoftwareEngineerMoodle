"""Data layer for user roles (#237, #240). Supabase access only - no business logic here.

The role lives in public.profiles (migration 004, owned by the team) - we never create
a second roles table."""
from uuid import UUID
import httpx
from app.data import supabase_client as db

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
    try:
        return db.select(PROFILES, f"select=role,status&id=eq.{uid}&limit=1",
                         access_token=access_token)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise InvalidAccessToken("Invalid or expired access token") from e
        raise
