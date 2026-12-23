from typing import Optional

from app.data import activity_repo
from app.models.activity import ActivityLog, ActivityLogCreate


class InvalidActivity(ValueError):
    pass


class ActivityStudentMismatch(PermissionError):
    pass


def log_student_activity(
    payload: ActivityLogCreate,
    authenticated_student_id: str,
    user_token: Optional[str] = None,
) -> ActivityLog:
    course_id = payload.course_id.strip()
    if not course_id:
        raise InvalidActivity("course_id must not be blank")
    if not authenticated_student_id:
        raise InvalidActivity("Authenticated student identity is required")
    if (
        payload.student_id is not None
        and payload.student_id != authenticated_student_id
    ):
        raise ActivityStudentMismatch("Cannot log activity for another student")
    metadata_student_id = (payload.metadata or {}).get("student_id")
    if (
        metadata_student_id is not None
        and metadata_student_id != authenticated_student_id
    ):
        raise ActivityStudentMismatch("Cannot log activity for another student")

    return activity_repo.insert_activity_log(
        student_id=authenticated_student_id,
        course_id=course_id,
        material_id=payload.material_id,
        activity_type=payload.activity_type,
        metadata=payload.metadata,
        user_token=user_token,
    )
