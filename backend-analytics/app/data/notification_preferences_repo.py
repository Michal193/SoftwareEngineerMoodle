"""Data repository for user notification preferences (Supabase/PostgREST access only).

All user-facing CRUD operations require and forward the caller's Bearer JWT
(`access_token`) with the public anon key so PostgreSQL RLS on
`public.notification_preferences` enforces row ownership (`auth.uid() = user_id`).
"""
from urllib.parse import quote

from app.data import supabase_client as db

PREFERENCES_TABLE = "notification_preferences"
UPSERT_CONFLICT_TARGET = "user_id,notification_type"
_SELECT_COLUMNS = "notification_type,email_enabled,in_app_enabled,frequency,updated_at"


def _require_user_context(user_id: str, access_token: str) -> tuple[str, str]:
    clean_user_id = user_id.strip() if isinstance(user_id, str) else ""
    clean_token = access_token.strip() if isinstance(access_token, str) else ""
    if not clean_user_id:
        raise ValueError("user_id is required to access notification preferences")
    if not clean_token:
        raise ValueError("access_token is required to enforce RLS on notification preferences")
    return clean_user_id, clean_token


def list_user_preferences(user_id: str, *, access_token: str) -> list[dict]:
    """Return all stored notification_preferences rows for the authenticated user."""
    clean_user_id, clean_token = _require_user_context(user_id, access_token)
    encoded_user_id = quote(clean_user_id, safe="")
    query = f"select={_SELECT_COLUMNS}&user_id=eq.{encoded_user_id}"
    rows = db.select(PREFERENCES_TABLE, query, access_token=clean_token)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Supabase returned an invalid response for notification_preferences")
    return rows


def upsert_user_preferences(
    user_id: str,
    preferences: list[dict],
    *,
    access_token: str,
) -> list[dict]:
    """Idempotently upsert one or more notification_preferences rows for the caller."""
    clean_user_id, clean_token = _require_user_context(user_id, access_token)
    if not preferences:
        return []

    # Always bind user_id from the verified JWT identity and whitelist mutable columns.
    payload = [
        {
            "user_id": clean_user_id,
            "notification_type": row["notification_type"],
            "email_enabled": bool(row["email_enabled"]),
            "in_app_enabled": bool(row["in_app_enabled"]),
            "frequency": row["frequency"],
        }
        for row in preferences
    ]

    rows = db.upsert(
        PREFERENCES_TABLE,
        payload,
        on_conflict=UPSERT_CONFLICT_TARGET,
        access_token=clean_token,
    )
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Supabase returned an invalid response for notification_preferences")
    return rows
