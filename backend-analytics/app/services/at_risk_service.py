"""Business logic and threshold rules for identifying at-risk students."""
from app.models.at_risk import (
    RiskLevel,
    RiskReason,
    RiskThresholds,
    StudentRiskAssessment,
    StudentRiskInput,
)

DEFAULT_THRESHOLDS = RiskThresholds()
CRITICAL_GRADE_CUTOFF = 50.0


def evaluate_student_risk(
    student: StudentRiskInput,
    thresholds: RiskThresholds = DEFAULT_THRESHOLDS,
) -> StudentRiskAssessment:
    """Evaluate a single student against the configured academic risk thresholds."""
    reasons: list[RiskReason] = []

    if (
        student.average_grade is not None
        and student.average_grade < thresholds.min_average_grade
    ):
        reasons.append(
            RiskReason(
                code="LOW_GRADE_AVERAGE",
                description=(
                    f"Average grade ({student.average_grade:.1f}) is below "
                    f"minimum threshold ({thresholds.min_average_grade:.1f})"
                ),
                actual_value=student.average_grade,
                threshold_value=thresholds.min_average_grade,
            )
        )

    if (
        student.consecutive_missed_assignments
        >= thresholds.max_consecutive_missed_assignments
    ):
        reasons.append(
            RiskReason(
                code="CONSECUTIVE_MISSED_ASSIGNMENTS",
                description=(
                    f"Missed {student.consecutive_missed_assignments} consecutive "
                    f"assignments (threshold: {thresholds.max_consecutive_missed_assignments})"
                ),
                actual_value=float(student.consecutive_missed_assignments),
                threshold_value=float(thresholds.max_consecutive_missed_assignments),
            )
        )

    if student.absences >= thresholds.max_absences:
        reasons.append(
            RiskReason(
                code="EXCESSIVE_ABSENCES",
                description=(
                    f"Recorded {student.absences} absences "
                    f"(threshold: {thresholds.max_absences})"
                ),
                actual_value=float(student.absences),
                threshold_value=float(thresholds.max_absences),
            )
        )

    if (
        thresholds.min_engagement_score is not None
        and student.engagement_score is not None
        and student.engagement_score < thresholds.min_engagement_score
    ):
        reasons.append(
            RiskReason(
                code="LOW_ENGAGEMENT",
                description=(
                    f"Engagement score ({student.engagement_score:.1f}) is below "
                    f"minimum threshold ({thresholds.min_engagement_score:.1f})"
                ),
                actual_value=student.engagement_score,
                threshold_value=thresholds.min_engagement_score,
            )
        )

    is_at_risk = len(reasons) > 0
    risk_level = _calculate_risk_level(student, reasons)

    return StudentRiskAssessment(
        student_id=student.student_id,
        student_name=student.student_name,
        is_at_risk=is_at_risk,
        risk_level=risk_level,
        reasons=reasons,
    )


def _calculate_risk_level(
    student: StudentRiskInput, reasons: list[RiskReason]
) -> RiskLevel:
    if not reasons:
        return "low"
    if len(reasons) >= 2 or (
        student.average_grade is not None
        and student.average_grade < CRITICAL_GRADE_CUTOFF
    ):
        return "high"
    return "medium"


def identify_at_risk_students(
    students: list[StudentRiskInput],
    thresholds: RiskThresholds = DEFAULT_THRESHOLDS,
) -> list[StudentRiskAssessment]:
    """Return all at-risk students sorted by severity (high risk first)."""
    severity_order = {"high": 0, "medium": 1, "low": 2}
    assessments = [evaluate_student_risk(s, thresholds) for s in students]
    at_risk = [a for a in assessments if a.is_at_risk]
    at_risk.sort(key=lambda a: severity_order[a.risk_level])
    return at_risk