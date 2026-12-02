"""Data layer: thin wrapper over the Supabase REST API (PostgREST).
Keys come only from environment variables (.env) - never hard-code them."""
import os
import httpx


class SupabaseNotConfigured(Exception):
    pass


def _config():
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_KEY", "")
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")
    return url.rstrip("/"), key


def _headers(key):
    return {"apikey": key, "Authorization": f"Bearer {key}",
            "Content-Type": "application/json", "Prefer": "return=representation"}


def select(table: str, query: str) -> list:
    url, key = _service_config()
    r = httpx.get(f"{url}/rest/v1/{table}?{query}", headers=_headers(key), timeout=10)
    r.raise_for_status()
    return r.json()


def insert(table: str, row: dict) -> list:
    url, key = _service_config()
    headers = {**_headers(key), "Prefer": "return=representation"}
    r = httpx.post(f"{url}/rest/v1/{table}", json=row, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def update(table: str, query: str, values: dict) -> list:
    url, key = _service_config()
    headers = {**_headers(key), "Prefer": "return=representation"}
    r = httpx.patch(f"{url}/rest/v1/{table}?{query}", json=values, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()

def _service_config() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY", "")
    if not url or not key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are missing in .env")
    return url, key


def get_authenticated_user(token: str) -> dict | None:
    """Validate a Bearer JWT with Supabase Auth and return the user object, or None if invalid."""
    url, key = _config()
    r = httpx.get(
        f"{url}/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    if r.status_code in (401, 403):
        return None
    r.raise_for_status()
    return r.json()
