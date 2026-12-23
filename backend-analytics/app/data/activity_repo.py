from urllib.parse import quote
from typing import Any, Optional

from app.data import supabase_client
from app.models.activity import ActivityLog, ActivityType

ACTIVITY_LOGS_TABLE = "student_activity_logs"


class ActivityLogPersistenceError(Exception):
    pass


def list_course_activity(
    course_id: str,
    user_token: Optional[str] = None,
) -> list[dict[str, Any]]:
    encoded_course_id = quote(course_id, safe="")
    rows = supabase_client.select(
        ACTIVITY_LOGS_TABLE,
        query=(
            "select=student_id,material_id,activity_type,metadata"
            f"&course_id=eq.{encoded_course_id}"
        ),
        user_token=user_token,
    )
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ActivityLogPersistenceError(
            "Supabase returned an invalid activity log response"
        )
    return rows


def insert_activity_log(
    student_id: str,
    course_id: str,
    activity_type: ActivityType,
    material_id: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
    user_token: Optional[str] = None,
) -> ActivityLog:
    row = {
        "student_id": student_id,
        "course_id": course_id,
        "material_id": material_id,
        "activity_type": activity_type,
        "metadata": metadata,
    }
    inserted = supabase_client.insert(
        ACTIVITY_LOGS_TABLE,
        row,
        user_token=user_token,
    )
    if not isinstance(inserted, list) or len(inserted) != 1 or not isinstance(inserted[0], dict):
        raise ActivityLogPersistenceError(
            "Supabase returned an invalid activity log response"
        )
    return ActivityLog.model_validate(inserted[0])
