"""Pydantic models for personal notification preferences (US #90 / Task #124).

Values and defaults mirror public.notification_preferences in
supabase/002_notification_preferences.sql and NotificationSettingsPage.
"""
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator


class NotificationType(str, Enum):
    GRADES = "grades"
    ASSIGNMENT_REMINDERS = "assignment_reminders"
    COURSE_UPDATES = "course_updates"
    SUBMISSIONS = "submissions"
    SYSTEM_ALERTS = "system_alerts"


class NotificationFrequency(str, Enum):
    IMMEDIATE = "immediate"
    DAILY = "daily"
    WEEKLY = "weekly"
    NONE = "none"


CANONICAL_NOTIFICATION_TYPES: tuple[NotificationType, ...] = (
    NotificationType.GRADES,
    NotificationType.ASSIGNMENT_REMINDERS,
    NotificationType.COURSE_UPDATES,
    NotificationType.SUBMISSIONS,
    NotificationType.SYSTEM_ALERTS,
)


def _reject_duplicate_types(items: list) -> list:
    seen: set[NotificationType] = set()
    duplicates: list[str] = []
    for item in items:
        if item.notification_type in seen:
            duplicates.append(item.notification_type.value)
        seen.add(item.notification_type)
    if duplicates:
        unique_dups = ", ".join(dict.fromkeys(duplicates))
        raise ValueError(f"Duplicate notification_type entries are not allowed: {unique_dups}")
    return items


class NotificationPreferenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notification_type: NotificationType
    email_enabled: StrictBool
    in_app_enabled: StrictBool
    frequency: NotificationFrequency


class NotificationPreferencesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preferences: list[NotificationPreferenceItem] = Field(
        ...,
        min_length=1,
        max_length=len(CANONICAL_NOTIFICATION_TYPES),
    )

    @field_validator("preferences")
    @classmethod
    def validate_unique_notification_types(
        cls,
        items: list[NotificationPreferenceItem],
    ) -> list[NotificationPreferenceItem]:
        return _reject_duplicate_types(items)


class NotificationPreferencePatchItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notification_type: NotificationType
    email_enabled: Optional[StrictBool] = None
    in_app_enabled: Optional[StrictBool] = None
    frequency: Optional[NotificationFrequency] = None

    @model_validator(mode="after")
    def validate_at_least_one_mutable_field(self) -> "NotificationPreferencePatchItem":
        if (
            self.email_enabled is None
            and self.in_app_enabled is None
            and self.frequency is None
        ):
            raise ValueError(
                "At least one of email_enabled, in_app_enabled, or frequency must be provided"
            )
        return self


class NotificationPreferencesPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preferences: list[NotificationPreferencePatchItem] = Field(
        ...,
        min_length=1,
        max_length=len(CANONICAL_NOTIFICATION_TYPES),
    )

    @field_validator("preferences")
    @classmethod
    def validate_unique_notification_types(
        cls,
        items: list[NotificationPreferencePatchItem],
    ) -> list[NotificationPreferencePatchItem]:
        return _reject_duplicate_types(items)


class NotificationPreferenceOut(BaseModel):
    notification_type: NotificationType
    email_enabled: bool
    in_app_enabled: bool
    frequency: NotificationFrequency
    updated_at: Optional[str] = None


class NotificationPreferencesResponse(BaseModel):
    user_id: str
    preferences: list[NotificationPreferenceOut]
