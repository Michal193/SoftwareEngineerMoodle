"""Data layer: thin wrapper over the Supabase REST API (PostgREST).
Keys come only from environment variables (.env) - never hard-code them."""
import os
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

import httpx


class SupabaseNotConfigured(Exception):
    pass


class SupabaseResponseError(Exception):
    pass


def _config():
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_KEY", "")
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")
    return url.rstrip("/"), key


def _headers(key):
    return {"apikey": key, "Authorization": f"Bearer {key}",
            "Content-Type": "application/json", "Prefer": "return=representation"}


def insert(table: str, row: dict) -> list:
    url, key = _config()
    r = httpx.post(f"{url}/rest/v1/{table}", json=row, headers=_headers(key), timeout=10)
    r.raise_for_status()
    return r.json()


def select(
    table: str,
    query: str = "select=*",
    access_token: str | None = None,
) -> list:
    url, key = _config()
    headers = _headers(key)
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    r = httpx.get(f"{url}/rest/v1/{table}?{query}", headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def get_material(material_id: str, course_id: str) -> dict | None:
    query = urlencode({
        "select": "*",
        "id": f"eq.{material_id}",
        "course_id": f"eq.{course_id}",
        "limit": "1",
    })
    try:
        rows = select("materials", query)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid material response") from exc
    if not isinstance(rows, list) or (rows and not isinstance(rows[0], dict)):
        raise SupabaseResponseError("Supabase returned an invalid material response")
    return rows[0] if rows else None


def get_submissions(course_id: str, assignment_id: str, access_token: str) -> list[dict]:
    query = urlencode({
        "select": "*",
        "course_id": f"eq.{course_id}",
        "assignment_id": f"eq.{assignment_id}",
        "order": "submitted_at.desc",
    })
    try:
        rows = select("submissions", query, access_token=access_token)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid submissions response") from exc
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise SupabaseResponseError("Supabase returned an invalid submissions response")
    return rows


def _encode_storage_path(storage_path: str, bucket_name: str) -> str:
    if (
        not isinstance(storage_path, str)
        or not storage_path
        or storage_path != storage_path.strip()
        or storage_path.startswith("/")
        or "\\" in storage_path
    ):
        raise SupabaseResponseError("Supabase storage path is invalid")

    segments = storage_path.split("/")
    if any(segment in ("", ".", "..") for segment in segments) or segments[0] == bucket_name:
        raise SupabaseResponseError("Supabase storage path is invalid")
    return "/".join(quote(segment, safe="") for segment in segments)


def _normalize_submission_signed_url(signed_url: str, base_url: str) -> str:
    try:
        parsed = urlsplit(signed_url)
        base = urlsplit(base_url)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid signed URL") from exc

    if base.scheme != "https":
        raise SupabaseResponseError("Supabase storage must use HTTPS")

    if parsed.scheme or parsed.netloc:
        try:
            same_host = parsed.hostname == base.hostname and parsed.port == base.port
        except ValueError as exc:
            raise SupabaseResponseError("Supabase returned an invalid signed URL") from exc
        if (
            parsed.scheme != "https"
            or not parsed.netloc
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

    return urlunsplit((base.scheme, base.netloc, path, parsed.query, parsed.fragment))


def validate_submission_file_url(file_url: str) -> str:
    url, _ = _config()
    try:
        parsed = urlsplit(file_url)
        base = urlsplit(url)
        same_host = parsed.hostname == base.hostname and parsed.port == base.port
    except (TypeError, ValueError) as exc:
        raise SupabaseResponseError("Submission file URL is invalid") from exc

    if (
        parsed.scheme != "https"
        or base.scheme != "https"
        or not parsed.netloc
        or not same_host
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise SupabaseResponseError("Submission file URL is not an allowed HTTPS URL")
    return file_url


def create_signed_submission_url(
    storage_path: str,
    expires_in: int,
    access_token: str,
) -> str:
    url, key = _config()
    encoded_path = _encode_storage_path(storage_path, "submissions")
    endpoint = f"{url}/storage/v1/object/sign/submissions/{encoded_path}"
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
    return _normalize_submission_signed_url(signed_url, url)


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
