"""Data layer: who owns a token (Supabase Auth) and which role Core gave that user."""
import os
from urllib.parse import quote

import httpx

from app.data.supabase_client import SupabaseNotConfigured


def _config() -> tuple[str, str]:
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_KEY", "")
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")
    return url, key


def get_profile(token: str, user_id: str) -> dict | None:
    """Return {role, status} from Core's profiles table, or None if there is no profile.

    Read with the user's own token: RLS only lets a user read her own row.
    """
    url, key = _config()
    response = httpx.get(
        f"{url.rstrip('/')}/rest/v1/profiles?select=role,status&id=eq.{quote(user_id, safe='')}",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    response.raise_for_status()
    rows = response.json()
    if isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict):
        return rows[0]
    return None


def get_user(token: str) -> dict | None:
    """Return the user of this token, or None if the token is not valid."""
    url, key = _config()

    response = httpx.get(
        f"{url.rstrip('/')}/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    if response.status_code in (401, 403):
        return None
    response.raise_for_status()
    return response.json()
