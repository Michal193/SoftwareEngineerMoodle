from typing import Any, Optional

from app.data import supabase_client
from app.models.activity import ActivityLog, ActivityType

ACTIVITY_LOGS_TABLE = "student_activity_logs"


class ActivityLogPersistenceError(Exception):
    pass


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
