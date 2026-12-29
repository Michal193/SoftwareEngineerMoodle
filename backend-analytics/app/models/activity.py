from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, field_validator

ActivityType = Literal[
    "course_view",
    "material_view",
    "material_click",
    "material_download",
]


class ActivityLogCreate(BaseModel):
    course_id: str
    material_id: Optional[str] = None
    activity_type: ActivityType
    metadata: Optional[dict[str, Any]] = None
    student_id: Optional[str] = None

    @field_validator("course_id")
    @classmethod
    def strip_and_require_course_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("course_id must not be blank")
        return value


class ActivityLog(BaseModel):
    id: int
    student_id: str
    course_id: str
    material_id: Optional[str] = None
    activity_type: ActivityType
    metadata: Optional[dict[str, Any]] = None
    created_at: datetime


class MaterialEngagementMetric(BaseModel):
    material_id: str
    material_title: Optional[str] = None
    material_type: Optional[str] = None
    last_activity_at: Optional[datetime] = None
    unique_viewers: int
    total_views: int
    average_dwell_seconds: float


class CourseEngagementSummary(BaseModel):
    course_id: str
    materials: list[MaterialEngagementMetric]
