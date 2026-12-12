"""Data layer: ask Supabase Auth who owns a token."""
import os

import httpx

from app.data.supabase_client import SupabaseNotConfigured


def get_user(token: str) -> dict | None:
    """Return the user of this token, or None if the token is not valid."""
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_KEY", "")
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")

    response = httpx.get(
        f"{url.rstrip('/')}/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    if response.status_code in (401, 403):
        return None
    response.raise_for_status()
    return response.json()
