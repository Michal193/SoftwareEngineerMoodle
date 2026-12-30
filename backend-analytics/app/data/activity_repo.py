from urllib.parse import quote
from typing import Any, Optional

from app.data import supabase_client
from app.models.activity import ActivityLog, ActivityType

ACTIVITY_LOGS_TABLE = "student_activity_logs"
ACTIVITY_PAGE_SIZE = 1000


class ActivityLogPersistenceError(Exception):
    pass


def list_course_activity(
    course_id: str,
    user_token: Optional[str] = None,
    page_size: int = ACTIVITY_PAGE_SIZE,
) -> list[dict[str, Any]]:
    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or page_size <= 0
    ):
        raise ValueError("page_size must be greater than zero")

    encoded_course_id = quote(course_id, safe="")
    all_rows: list[dict[str, Any]] = []
    offset = 0

    while True:
        rows = supabase_client.select(
            ACTIVITY_LOGS_TABLE,
            query=(
                "select=id,student_id,material_id,activity_type,metadata"
                f"&course_id=eq.{encoded_course_id}"
                f"&order=id.asc&limit={page_size}&offset={offset}"
            ),
            user_token=user_token,
        )
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ActivityLogPersistenceError(
                "Supabase returned an invalid activity log response"
            )

        all_rows.extend(rows)
        if len(rows) < page_size:
            return all_rows
        offset += page_size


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
