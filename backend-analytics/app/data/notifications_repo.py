"""Data repository for notifications and notification preferences (Supabase access only)."""
from app.data import supabase_client as db

PREFERENCES_TABLE = "notification_preferences"
NOTIFICATIONS_TABLE = "notifications"


def get_user_preference(user_id: str, notification_type: str) -> dict | None:
    query = (
        f"select=*&user_id=eq.{user_id}"
        f"&notification_type=eq.{notification_type}"
        f"&limit=1"
    )
    rows = db.select(PREFERENCES_TABLE, query)
    return rows[0] if rows else None


def insert_notification(row: dict) -> dict:
    rows = db.insert(NOTIFICATIONS_TABLE, row)
    return rows[0] if rows else {}


def list_notifications(
    user_id: str,
    unread_only: bool = False,
    limit: int = 50,
    access_token: str | None = None,
) -> list[dict]:
    query = f"select=*&user_id=eq.{user_id}&order=created_at.desc&limit={limit}"
    if unread_only:
        query += "&is_read=eq.false"
    return db.select(NOTIFICATIONS_TABLE, query, access_token=access_token)


def mark_notification_read(
    notification_id: int,
    user_id: str,
    read_at: str,
    access_token: str | None = None,
) -> dict | None:
    if not user_id:
        raise ValueError("user_id is required to mark a notification as read")
    query = f"id=eq.{notification_id}&user_id=eq.{user_id}"
    rows = db.update(
        NOTIFICATIONS_TABLE,
        query,
        {"is_read": True, "read_at": read_at},
        access_token=access_token,
    )
    return rows[0] if rows else None
