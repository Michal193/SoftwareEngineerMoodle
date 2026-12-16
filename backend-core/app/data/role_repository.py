"""Data layer for user roles (#237, #240). Supabase access only - no business logic here."""
import httpx
from app.data import supabase_client as db

TABLE = "user_roles"
PROFILES = "profiles"


class InvalidAccessToken(Exception):
    """Supabase rejected the user's access_token (expired / malformed / wrong project)."""


def fetch_role_rows(access_token: str) -> list:
    """Return the role row(s) the user is allowed to see.

    We do NOT filter by user_id: the request runs with the user's own access_token,
    and the RLS policy on user_roles returns only that user's row (or an empty list
    if no role was assigned)."""
    try:
        return db.select(TABLE, "select=role&limit=1", access_token=access_token)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise InvalidAccessToken("Invalid or expired access token") from e
        raise


def fetch_profile_rows(access_token: str) -> list:
    """Return the caller's own profiles row (role + status) - the same source the login uses (#240).

    RLS (profiles_read_own) lets a signed-in user read only her/his own row, so we never
    filter by a user id that the client could fake."""
    try:
        return db.select(PROFILES, "select=role,status&limit=1", access_token=access_token)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise InvalidAccessToken("Invalid or expired access token") from e
        raise
