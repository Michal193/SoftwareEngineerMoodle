"""Data layer: thin wrapper over the Supabase REST API (PostgREST).
Keys come only from environment variables (.env) - never hard-code them."""
import os
from typing import Optional
import httpx


class SupabaseNotConfigured(Exception):
    pass


class UnauthorizedUser(Exception):
    pass


def _config() -> tuple[str, str]:
    url, key = os.getenv("SUPABASE_URL", "").strip(), os.getenv("SUPABASE_KEY", "").strip()
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")
    return url.rstrip("/"), key


def _service_config() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    anon_key = os.getenv("SUPABASE_KEY", "").strip()
    key = service_key if service_key and "your_" not in service_key else anon_key
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are missing in .env")
    return url, key


def _headers(key: str, user_token: Optional[str] = None) -> dict[str, str]:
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
    r.raise_for_status()
    if not _email_assurance(url, key, token):
        raise UnauthorizedUser("Second factor required")
    return r.json()


def _email_assurance(url, key, token):
    if os.getenv("CORE_EMAIL_2FA_ENABLED") != "true":
        return True
    assurance = httpx.post(f"{url}/rest/v1/rpc/core_session_allowed", json={},
                           headers={"apikey": key, "Authorization": f"Bearer {token}"}, timeout=5)
    if assurance.status_code in (401, 403):
        return False
    assurance.raise_for_status()
    return assurance.json() is True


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
    if not _email_assurance(url, key, token):
        return None
    return r.json()


def select(
    table: str,
    query: str = "select=*",
    user_token: Optional[str] = None,
    access_token: Optional[str] = None,
) -> list:
    token = access_token or user_token
    if token:
        url, key = _config()
        headers = _headers(key, user_token=token)
    else:
        url, key = _service_config()
        headers = _headers(key)
    r = httpx.get(f"{url}/rest/v1/{table}?{query}", headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def insert(table: str, row: dict, user_token: Optional[str] = None) -> list:
    if user_token:
        url, key = _config()
        headers = _headers(key, user_token=user_token)
    else:
        url, key = _service_config()
        headers = _headers(key)
    r = httpx.post(f"{url}/rest/v1/{table}", json=row, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def upsert(
    table: str,
    rows: list[dict] | dict,
    *,
    on_conflict: str,
    user_token: Optional[str] = None,
    access_token: Optional[str] = None,
) -> list:
    """Idempotently insert or update rows via PostgREST merge-duplicates upsert."""
    if isinstance(rows, list) and not rows:
        return []
    token = access_token or user_token
    if token:
        url, key = _config()
        headers = _headers(key, user_token=token)
    else:
        url, key = _service_config()
        headers = _headers(key)
    headers["Prefer"] = "resolution=merge-duplicates,return=representation"
    endpoint = f"{url}/rest/v1/{table}?on_conflict={on_conflict}"
    r = httpx.post(endpoint, json=rows, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def bulk_insert(
    table: str,
    rows: list[dict],
    *,
    ignore_duplicates: bool = False,
    on_conflict: Optional[str] = None,
    user_token: Optional[str] = None,
    timeout: float = 15,
) -> list:
    """Insert multiple rows in a single PostgREST request (supports idempotent upsert)."""
    if not rows:
        return []
    if user_token:
        url, key = _config()
        headers = _headers(key, user_token=user_token)
    else:
        url, key = _service_config()
        headers = _headers(key)
    if ignore_duplicates:
        headers["Prefer"] = "resolution=ignore-duplicates,return=representation"
    endpoint = f"{url}/rest/v1/{table}"
    if on_conflict:
        endpoint = f"{endpoint}?on_conflict={on_conflict}"
    r = httpx.post(endpoint, json=rows, headers=headers, timeout=timeout)
    r.raise_for_status()
    return r.json()


def update(
    table: str,
    query: str,
    data: dict,
    user_token: Optional[str] = None,
    access_token: Optional[str] = None,
) -> list:
    token = access_token or user_token
    if token:
        url, key = _config()
        headers = _headers(key, user_token=token)
    else:
        url, key = _service_config()
        headers = _headers(key)
    r = httpx.patch(f"{url}/rest/v1/{table}?{query}", json=data, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def delete(table: str, query: str, user_token: Optional[str] = None) -> list:
    if user_token:
        url, key = _config()
        headers = _headers(key, user_token=user_token)
    else:
        url, key = _service_config()
        headers = _headers(key)
    r = httpx.delete(f"{url}/rest/v1/{table}?{query}", headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def rpc(
    fn_name: str,
    params: Optional[dict] = None,
    user_token: Optional[str] = None,
    timeout: float = 10,
):
    """Call a Postgres/Supabase RPC function via /rest/v1/rpc/<fn_name>."""
    if user_token:
        url, key = _config()
        headers = _headers(key, user_token=user_token)
    else:
        url, key = _service_config()
        headers = _headers(key)
    r = httpx.post(
        f"{url}/rest/v1/rpc/{fn_name}",
        json=params or {},
        headers=headers,
        timeout=timeout,
    )
    r.raise_for_status()
    return r.json()