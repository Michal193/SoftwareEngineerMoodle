import os
from uuid import UUID

import httpx

from app.data.supabase_client import SupabaseNotConfigured, _config


def verified_user_id(token: str) -> UUID | None:
    url, key = _config()
    response = httpx.get(
        f"{url}/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    if response.status_code in (401, 403):
        return None
    response.raise_for_status()
    return UUID(response.json()["id"])


def read_summaries(token: str, user_id: UUID, **filters) -> list[dict]:
    url, key = _config()
    response = httpx.get(
        f"{url}/rest/v1/saved_summaries",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        params={**filters, "user_id": f"eq.{user_id}"},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def insert_summary(row: dict) -> dict:
    url, _ = _config()
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if not service_key or "your_" in service_key:
        raise SupabaseNotConfigured("Summary write credentials missing")
    response = httpx.post(
        f"{url}/rest/v1/saved_summaries",
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Prefer": "return=representation",
        },
        json=row,
        timeout=10,
    )
    response.raise_for_status()
    return response.json()[0]
