"""Data layer: thin wrapper over the Supabase REST API (PostgREST).
Keys come only from environment variables (.env) - never hard-code them."""
import logging
import os
from typing import Literal
from uuid import UUID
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


def insert(table: str, row: dict) -> list:
    url, key = _config()
    r = httpx.post(f"{url}/rest/v1/{table}", json=row, headers=_headers(key), timeout=10)
    r.raise_for_status()
    return r.json()


def select(table: str, query: str = "select=*") -> list:
    url, key = _config()
    r = httpx.get(f"{url}/rest/v1/{table}?{query}", headers=_headers(key), timeout=10)
    r.raise_for_status()
    return r.json()


def select_as_user(table: str, token: str, params: dict) -> list:
    url, key = _config()
    response = httpx.get(
        f"{url}/rest/v1/{table}",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        params=params,
        timeout=10,
    )
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError("Expected a list from Supabase")
    return rows


async def verified_user_id(token: str) -> UUID | None:
    url, key = _config()
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.get(
            f"{url}/auth/v1/user",
            headers={"apikey": key, "Authorization": f"Bearer {token}"},
        )
        if response.status_code in (401, 403):
            return None
        response.raise_for_status()
        user_id = UUID(response.json()["id"])
        if os.getenv("CORE_EMAIL_2FA_ENABLED") == "true":
            assurance = await client.post(f"{url}/rest/v1/rpc/core_session_allowed", json={},
                                          headers={"apikey": key, "Authorization": f"Bearer {token}"})
            if assurance.status_code in (401, 403):
                return None
            assurance.raise_for_status()
            if assurance.json() is not True:
                return None
        return user_id


async def save_ai_summary(token: str, source_text: str, summary: str, detail_level: str) -> None:
    """Store a generation under the caller's JWT without returning the source."""
    try:
        url, key = _config()
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.post(
                f"{url}/rest/v1/ai_summaries",
                headers={"apikey": key, "Authorization": f"Bearer {token}", "Prefer": "return=minimal"},
                json={"source_text": source_text, "summary": summary, "detail_level": detail_level},
            )
            response.raise_for_status()
    except (SupabaseNotConfigured, httpx.HTTPError):
        logging.getLogger(__name__).warning("AI summary persistence failed")


def save_summary(source: Literal["demo", "course"], token: str, params: dict) -> UUID:
    url, key = _config()
    response = httpx.post(
        f"{url}/rest/v1/rpc/save_{source}_summary",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        json=params,
        timeout=10,
    )
    response.raise_for_status()
    return UUID(response.json())
