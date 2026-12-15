"""Data layer: thin wrapper over Supabase REST and Storage APIs."""

import os
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

import httpx


class SupabaseNotConfigured(Exception):
    pass


class SupabaseResponseError(Exception):
    pass


def _config() -> tuple[str, str]:
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_KEY", "")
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


def get_material(material_id: str, course_id: str) -> dict | None:
    query = urlencode(
        {
            "select": "*",
            "id": f"eq.{material_id}",
            "course_id": f"eq.{course_id}",
            "limit": "1",
        }
    )
    try:
        rows = select("materials", query)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid material response") from exc
    if not isinstance(rows, list) or (rows and not isinstance(rows[0], dict)):
        raise SupabaseResponseError("Supabase returned an invalid material response")
    return rows[0] if rows else None


def create_signed_material_url(storage_path: str, expires_in: int, access_token: str) -> str:
    url, key = _config()
    encoded_path = "/".join(quote(segment, safe="") for segment in storage_path.split("/"))
    endpoint = f"{url}/storage/v1/object/sign/course-materials/{encoded_path}"
    headers = _headers(key)
    headers["Authorization"] = f"Bearer {access_token}"
    response = httpx.post(
        endpoint,
        json={"expiresIn": expires_in},
        headers=headers,
        timeout=10,
    )
    response.raise_for_status()

    try:
        payload = response.json()
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid signing response") from exc

    if not isinstance(payload, dict):
        raise SupabaseResponseError("Supabase returned an invalid signing response")
    signed_url = payload.get("signedURL") or payload.get("signedUrl")
    if not isinstance(signed_url, str) or not signed_url:
        raise SupabaseResponseError("Supabase signing response did not contain a signed URL")

    try:
        parsed = urlsplit(signed_url)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid signed URL") from exc
    if parsed.scheme or parsed.netloc:
        base = urlsplit(url)
        try:
            same_host = parsed.hostname == base.hostname and parsed.port == base.port
        except ValueError as exc:
            raise SupabaseResponseError("Supabase returned an invalid signed URL") from exc
        if (
            parsed.scheme != "https"
            or base.scheme != "https"
            or parsed.scheme != base.scheme
            or not same_host
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise SupabaseResponseError("Supabase returned an unexpected signed URL")
        return signed_url

    if parsed.path.startswith("/storage/v1/"):
        path = parsed.path
    elif parsed.path.startswith("/"):
        path = f"/storage/v1{parsed.path}"
    else:
        path = f"/storage/v1/{parsed.path}"

    base = urlsplit(url)
    return urlunsplit((base.scheme, base.netloc, path, parsed.query, parsed.fragment))
