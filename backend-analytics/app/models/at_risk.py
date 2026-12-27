from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field

RiskLevel = Literal["low", "medium", "high"]


class RiskThresholds(BaseModel):
    """Configurable threshold rules for identifying academically at-risk students."""

    min_average_grade: float = Field(default=60.0, ge=0.0, le=100.0)
    max_consecutive_missed_assignments: int = Field(default=2, ge=1)
    max_absences: int = Field(default=3, ge=1)
    min_engagement_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class RiskReason(BaseModel):
    code: str
    description: str
    actual_value: float
    threshold_value: float


class StudentRiskInput(BaseModel):
    student_id: str
    student_name: Optional[str] = None
    average_grade: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    consecutive_missed_assignments: int = Field(default=0, ge=0)
    absences: int = Field(default=0, ge=0)
    engagement_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class StudentRiskAssessment(BaseModel):
    student_id: str
    student_name: Optional[str] = None
    is_at_risk: bool
    risk_level: RiskLevel
    reasons: list[RiskReason] = Field(default_factory=list)


class AtRiskScanSummary(BaseModel):
    scanned_count: int = Field(ge=0)
    at_risk_count: int = Field(ge=0)
    high_risk_count: int = Field(ge=0)
    updated_count: int = Field(ge=0)
    ran_at: datetime