"""Data layer: thin wrapper over Supabase REST and Storage APIs."""

import os
from urllib.parse import quote

import httpx


class SupabaseNotConfigured(Exception):
    pass


def _config() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "")
    key = os.getenv("SUPABASE_KEY", "")
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")
    return url.rstrip("/"), key


def _storage_config() -> tuple[str, str, str]:
    url, key = _config()
    email = os.getenv("SUPABASE_STORAGE_USER_EMAIL", "")
    password = os.getenv("SUPABASE_STORAGE_USER_PASSWORD", "")
    if not email or not password or "your_" in email or "your_" in password:
        raise SupabaseNotConfigured(
            "The backend-only Supabase Storage uploader credentials are missing"
        )

    response = httpx.post(
        f"{url}/auth/v1/token?grant_type=password",
        json={"email": email, "password": password},
        headers={"apikey": key, "Content-Type": "application/json"},
        timeout=10,
    )
    response.raise_for_status()
    session = response.json()
    app_metadata = (session.get("user") or {}).get("app_metadata") or {}
    access_token = session.get("access_token")
    if (
        app_metadata.get("storage_role") != "course_materials_uploader"
        or not access_token
    ):
        raise SupabaseNotConfigured(
            "The configured Supabase user is not authorized for course-material Storage"
        )
    return url, key, access_token


def _headers(key: str) -> dict[str, str]:
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def insert(table: str, row: dict) -> list:
    url, key = _config()
    response = httpx.post(
        f"{url}/rest/v1/{table}",
        json=row,
        headers=_headers(key),
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def select(table: str, query: str = "select=*") -> list:
    url, key = _config()
    response = httpx.get(
        f"{url}/rest/v1/{table}?{query}",
        headers=_headers(key),
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def update(table: str, row: dict, query: str) -> list:
    url, key = _config()
    response = httpx.patch(
        f"{url}/rest/v1/{table}?{query}",
        json=row,
        headers=_headers(key),
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def upload_storage_object(
    bucket: str,
    path: str,
    content: bytes,
    content_type: str,
) -> None:
    url, key, access_token = _storage_config()
    object_path = quote(path, safe="/")
    response = httpx.post(
        f"{url}/storage/v1/object/{quote(bucket, safe='')}/{object_path}",
        content=content,
        headers={
            "apikey": key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": content_type,
            "x-upsert": "false",
        },
        timeout=30,
    )
    response.raise_for_status()


def delete_storage_object(bucket: str, path: str) -> None:
    url, key, access_token = _storage_config()
    response = httpx.request(
        "DELETE",
        f"{url}/storage/v1/object/{quote(bucket, safe='')}",
        json={"prefixes": [path]},
        headers={
            "apikey": key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        timeout=10,
    )
    response.raise_for_status()
