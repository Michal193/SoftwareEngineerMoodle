import math
from datetime import datetime, timezone
from typing import Literal, Optional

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


EngagementSortBy = Literal[
    "material",
    "date",
    "total_views",
    "unique_viewers",
    "average_dwell_seconds",
]
EngagementSortOrder = Literal["asc", "desc"]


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


def _normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _activity_datetime(value: object) -> Optional[datetime]:
    if isinstance(value, datetime):
        return _normalize_datetime(value)
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return _normalize_datetime(parsed)


def get_material_engagement_metrics(
    course_id: str,
    user_token: Optional[str] = None,
    *,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    material_type: Optional[str] = None,
    student_id: Optional[str] = None,
    sort_by: EngagementSortBy = "material",
    sort_order: EngagementSortOrder = "asc",
) -> CourseEngagementSummary:
    cleaned_course_id = course_id.strip()
    if not cleaned_course_id:
        raise ValueError("course_id must not be blank")
    if sort_by not in {
        "material",
        "date",
        "total_views",
        "unique_viewers",
        "average_dwell_seconds",
    }:
        raise ValueError("Unsupported engagement sort field")
    if sort_order not in {"asc", "desc"}:
        raise ValueError("Unsupported engagement sort order")

    start = _normalize_datetime(date_from) if date_from is not None else None
    end = _normalize_datetime(date_to) if date_to is not None else None
    if start is not None and end is not None and start > end:
        raise ValueError("date_from must be before or equal to date_to")

    cleaned_material_type = material_type.strip() if material_type is not None else None
    if material_type is not None and not cleaned_material_type:
        raise ValueError("material_type must not be blank")
    cleaned_student_id = student_id.strip() if student_id is not None else None
    if student_id is not None and not cleaned_student_id:
        raise ValueError("student_id must not be blank")

    activity_rows = activity_repo.list_course_activity(
        cleaned_course_id,
        user_token=user_token,
        date_from=start,
        date_to=end,
        material_type=cleaned_material_type,
        student_id=cleaned_student_id,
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
                "material_type": None,
                "last_activity_at": None,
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

        row_material_type = (
            metadata.get("material_type") if isinstance(metadata, dict) else None
        )
        if (
            metric["material_type"] is None
            and isinstance(row_material_type, str)
            and row_material_type.strip()
        ):
            metric["material_type"] = row_material_type.strip()

        activity_at = _activity_datetime(row.get("created_at"))
        if activity_at is not None and (
            metric["last_activity_at"] is None
            or activity_at > metric["last_activity_at"]
        ):
            metric["last_activity_at"] = activity_at

        if row.get("activity_type") != "material_view":
            continue

        student_id = row.get("student_id")
        if isinstance(student_id, str) and student_id:
            metric["viewers"].add(student_id)
        metric["total_views"] += 1
        metric["dwell_seconds"] += _dwell_seconds(metadata)

    material_values = [
        MaterialEngagementMetric(
            material_id=material_id,
            material_title=values["material_title"],
            material_type=values["material_type"],
            last_activity_at=values["last_activity_at"],
            unique_viewers=len(values["viewers"]),
            total_views=values["total_views"],
            average_dwell_seconds=(
                values["dwell_seconds"] / values["total_views"]
                if values["total_views"]
                else 0.0
            ),
        )
        for material_id, values in metrics_by_material.items()
    ]

    descending = sort_order == "desc"
    if sort_by == "date":
        dated_materials = [
            material for material in material_values
            if material.last_activity_at is not None
        ]
        undated_materials = [
            material for material in material_values
            if material.last_activity_at is None
        ]
        material_values = sorted(
            dated_materials,
            key=lambda material: material.last_activity_at,
            reverse=descending,
        ) + sorted(undated_materials, key=lambda material: material.material_id)
    elif sort_by == "material":
        material_values.sort(
            key=lambda material: (
                (material.material_title or material.material_id).casefold(),
                material.material_id,
            ),
            reverse=descending,
        )
    else:
        material_values.sort(
            key=lambda material: (
                getattr(material, sort_by),
                material.material_id,
            ),
            reverse=descending,
        )

    return CourseEngagementSummary(
        course_id=cleaned_course_id,
        materials=material_values,
    )
