"""Models for automated 24-hour assignment deadline reminder jobs (US #89 / Task #169)."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class PendingAssignmentReminder(BaseModel):
    student_id: str
    student_email: str
    student_name: Optional[str] = None
    course_id: str
    course_name: str
    assignment_id: str
    assignment_title: str
    due_date: datetime
    assignment_status: Optional[str] = "open"
    is_open: bool = True
    is_archived: bool = False
    already_submitted: bool = False
    email_opted_out: bool = False


class AssignmentReminderRunSummary(BaseModel):
    window_start: datetime
    window_end: datetime
    scanned_count: int = Field(default=0, ge=0)
    eligible_count: int = Field(default=0, ge=0)
    sent_count: int = Field(default=0, ge=0)
    failed_count: int = Field(default=0, ge=0)
    skipped_count: int = Field(default=0, ge=0)
    recorded_count: int = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    ran_at: datetime
