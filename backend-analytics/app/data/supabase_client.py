"""Data layer: thin wrapper over the Supabase REST API (PostgREST).
Keys come only from environment variables (.env) - never hard-code them."""
import os
from typing import Optional
import httpx


class SupabaseNotConfigured(Exception):
    pass


class UnauthorizedUser(Exception):
    pass


def _config():
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_KEY", "")
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")
    return url.rstrip("/"), key


def _headers(key: str, user_token: Optional[str] = None):
    bearer = user_token or key
    return {
        "apikey": key,
        "Authorization": f"Bearer {bearer}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def get_user_from_token(token: str) -> dict:
    """Verify a Supabase JWT via /auth/v1/user and return the authenticated user object."""
    url, key = _config()
    r = httpx.get(
        f"{url}/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    if r.status_code in (401, 403):
        raise UnauthorizedUser("Invalid or expired authentication token")
def _user_headers(anon_key: str, access_token: str) -> dict[str, str]:
    """Build PostgREST headers using the anon key and caller JWT so PostgreSQL RLS applies."""
    return {
        "apikey": anon_key,
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def select(table: str, query: str, access_token: str | None = None) -> list:
    if access_token:
        url, anon_key = _config()
        headers = _user_headers(anon_key, access_token)
    else:
        url, key = _service_config()
        headers = _headers(key)
    r = httpx.get(f"{url}/rest/v1/{table}?{query}", headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def insert(table: str, row: dict) -> list:
    url, key = _service_config()
    headers = {**_headers(key), "Prefer": "return=representation"}
    r = httpx.post(f"{url}/rest/v1/{table}", json=row, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def insert(table: str, row: dict, user_token: Optional[str] = None) -> list:
    url, key = _config()
    r = httpx.post(
        f"{url}/rest/v1/{table}",
        json=row,
        headers=_headers(key, user_token=user_token),
        timeout=10,
    )
def update(table: str, query: str, values: dict, access_token: str | None = None) -> list:
    if access_token:
        url, anon_key = _config()
        headers = _user_headers(anon_key, access_token)
    else:
        url, key = _service_config()
        headers = {**_headers(key), "Prefer": "return=representation"}
    r = httpx.patch(f"{url}/rest/v1/{table}?{query}", json=values, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def _service_config() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    anon_key = os.getenv("SUPABASE_KEY", "").strip()
    key = service_key if service_key and "your_" not in service_key else anon_key
    if not url or not key or "your_" in url or "your_" in key:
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


def select(table: str, query: str = "select=*", user_token: Optional[str] = None) -> list:
    url, key = _config()
    r = httpx.get(
        f"{url}/rest/v1/{table}?{query}",
        headers=_headers(key, user_token=user_token),
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def update(table: str, query: str, data: dict, user_token: Optional[str] = None) -> list:
    url, key = _config()
    r = httpx.patch(
        f"{url}/rest/v1/{table}?{query}",
        json=data,
        headers=_headers(key, user_token=user_token),
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def delete(table: str, query: str, user_token: Optional[str] = None) -> list:
    url, key = _config()
    r = httpx.delete(
        f"{url}/rest/v1/{table}?{query}",
        headers=_headers(key, user_token=user_token),
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def rpc(fn_name: str, params: Optional[dict] = None, user_token: Optional[str] = None):
    """Call a Postgres/Supabase RPC function via /rest/v1/rpc/<fn_name>."""
    url, key = _config()
    r = httpx.post(
        f"{url}/rest/v1/rpc/{fn_name}",
        json=params or {},
        headers=_headers(key, user_token=user_token),
        timeout=10,
    )
    r.raise_for_status()
    return r.json()
