"""Business logic for retrieving and updating personal notification preferences (US #90 / Task #124).

Synthesizes deterministic defaults matching supabase/002_notification_preferences.sql
for first-time users or partially configured preference sets, without mutating state on GET.
"""
from app.data import notification_preferences_repo as repo
from app.models.notification_preference import (
    CANONICAL_NOTIFICATION_TYPES,
    NotificationFrequency,
    NotificationPreferenceItem,
    NotificationPreferenceOut,
    NotificationPreferencePatchItem,
    NotificationPreferencesResponse,
    NotificationType,
)

DEFAULT_EMAIL_ENABLED = True
DEFAULT_IN_APP_ENABLED = True
DEFAULT_FREQUENCY = NotificationFrequency.IMMEDIATE


def _default_preference(notification_type: NotificationType) -> NotificationPreferenceOut:
    return NotificationPreferenceOut(
        notification_type=notification_type,
        email_enabled=DEFAULT_EMAIL_ENABLED,
        in_app_enabled=DEFAULT_IN_APP_ENABLED,
        frequency=DEFAULT_FREQUENCY,
        updated_at=None,
    )


def _parse_stored_row(row: dict) -> NotificationPreferenceOut | None:
    try:
        notification_type = NotificationType(row["notification_type"])
    except (KeyError, ValueError, TypeError):
        return None

    raw_frequency = row.get("frequency")
    try:
        frequency = (
            NotificationFrequency(raw_frequency)
            if raw_frequency is not None
            else DEFAULT_FREQUENCY
        )
    except (ValueError, TypeError):
        frequency = DEFAULT_FREQUENCY

    email_enabled = row.get("email_enabled")
    in_app_enabled = row.get("in_app_enabled")
    updated_at = row.get("updated_at")
    return NotificationPreferenceOut(
        notification_type=notification_type,
        email_enabled=email_enabled if isinstance(email_enabled, bool) else DEFAULT_EMAIL_ENABLED,
        in_app_enabled=in_app_enabled if isinstance(in_app_enabled, bool) else DEFAULT_IN_APP_ENABLED,
        frequency=frequency,
        updated_at=str(updated_at) if updated_at is not None else None,
    )


def _merge_with_defaults(stored_rows: list[dict]) -> list[NotificationPreferenceOut]:
    by_type: dict[NotificationType, NotificationPreferenceOut] = {}
    for row in stored_rows:
        parsed = _parse_stored_row(row)
        if parsed is not None:
            by_type[parsed.notification_type] = parsed

    return [
        by_type.get(notification_type) or _default_preference(notification_type)
        for notification_type in CANONICAL_NOTIFICATION_TYPES
    ]


def get_user_preferences(
    user_id: str,
    *,
    access_token: str,
) -> NotificationPreferencesResponse:
    """Retrieve the caller's notification preferences merged with canonical defaults."""
    stored_rows = repo.list_user_preferences(user_id, access_token=access_token)
    return NotificationPreferencesResponse(
        user_id=user_id,
        preferences=_merge_with_defaults(stored_rows),
    )


def update_user_preferences(
    user_id: str,
    updates: list[NotificationPreferenceItem],
    *,
    access_token: str,
) -> NotificationPreferencesResponse:
    """Upsert one or more notification preferences and return the complete merged set."""
    rows_to_upsert = [
        {
            "notification_type": item.notification_type.value,
            "email_enabled": item.email_enabled,
            "in_app_enabled": item.in_app_enabled,
            "frequency": item.frequency.value,
        }
        for item in updates
    ]
    saved_rows = repo.upsert_user_preferences(
        user_id,
        rows_to_upsert,
        access_token=access_token,
    )

    if len(updates) < len(CANONICAL_NOTIFICATION_TYPES):
        # Preserve any previously saved preferences for types not included in this update.
        all_rows = repo.list_user_preferences(user_id, access_token=access_token)
        merged = _merge_with_defaults([*all_rows, *saved_rows])
    else:
        merged = _merge_with_defaults(saved_rows)

    return NotificationPreferencesResponse(user_id=user_id, preferences=merged)


def patch_user_preferences(
    user_id: str,
    patches: list[NotificationPreferencePatchItem],
    *,
    access_token: str,
) -> NotificationPreferencesResponse:
    """Partially update fields on one or more notification preferences without wiping others."""
    existing_rows = repo.list_user_preferences(user_id, access_token=access_token)
    current_by_type = {
        pref.notification_type: pref for pref in _merge_with_defaults(existing_rows)
    }

    rows_to_upsert: list[dict] = []
    for patch in patches:
        current = current_by_type[patch.notification_type]
        rows_to_upsert.append(
            {
                "notification_type": patch.notification_type.value,
                "email_enabled": (
                    patch.email_enabled
                    if patch.email_enabled is not None
                    else current.email_enabled
                ),
                "in_app_enabled": (
                    patch.in_app_enabled
                    if patch.in_app_enabled is not None
                    else current.in_app_enabled
                ),
                "frequency": (
                    patch.frequency.value
                    if patch.frequency is not None
                    else current.frequency.value
                ),
            }
        )

    saved_rows = repo.upsert_user_preferences(
        user_id,
        rows_to_upsert,
        access_token=access_token,
    )
    merged = _merge_with_defaults([*existing_rows, *saved_rows])
    return NotificationPreferencesResponse(user_id=user_id, preferences=merged)
