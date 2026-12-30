import math
from typing import Optional

from app.data import activity_repo
from app.models.activity import (
    ActivityLog,
    ActivityLogCreate,
    CourseEngagementSummary,
    MaterialEngagementMetric,
)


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


def _dwell_seconds(metadata: object) -> float:
    if not isinstance(metadata, dict):
        return 0.0
    value = metadata.get("duration_seconds")
    if value is None:
        value = metadata.get("dwell_seconds")
    if isinstance(value, bool) or value is None:
        return 0.0
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(seconds) or seconds < 0:
        return 0.0
    return seconds


def get_material_engagement_metrics(
    course_id: str,
    user_token: Optional[str] = None,
) -> CourseEngagementSummary:
    cleaned_course_id = course_id.strip()
    if not cleaned_course_id:
        raise ValueError("course_id must not be blank")

    activity_rows = activity_repo.list_course_activity(
        cleaned_course_id,
        user_token=user_token,
    )
    metrics_by_material: dict[str, dict] = {}

    for row in activity_rows:
        material_id = row.get("material_id")
        if not isinstance(material_id, str) or not material_id:
            continue

        metric = metrics_by_material.setdefault(
            material_id,
            {
                "material_title": None,
                "viewers": set(),
                "total_views": 0,
                "dwell_seconds": 0.0,
            },
        )
        metadata = row.get("metadata")
        material_title = (
            metadata.get("material_title") if isinstance(metadata, dict) else None
        )
        if metric["material_title"] is None and isinstance(material_title, str):
            metric["material_title"] = material_title

        if row.get("activity_type") != "material_view":
            continue

        student_id = row.get("student_id")
        if isinstance(student_id, str) and student_id:
            metric["viewers"].add(student_id)
        metric["total_views"] += 1
        metric["dwell_seconds"] += _dwell_seconds(metadata)

    materials = [
        MaterialEngagementMetric(
            material_id=material_id,
            material_title=values["material_title"],
            unique_viewers=len(values["viewers"]),
            total_views=values["total_views"],
            average_dwell_seconds=(
                values["dwell_seconds"] / values["total_views"]
                if values["total_views"]
                else 0.0
            ),
        )
        for material_id, values in sorted(metrics_by_material.items())
    ]
    return CourseEngagementSummary(
        course_id=cleaned_course_id,
        materials=materials,
    )
