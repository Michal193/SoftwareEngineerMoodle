from app.models.at_risk import RiskThresholds, StudentRiskInput
from app.services.at_risk_service import (
    evaluate_student_risk,
    identify_at_risk_students,
)


def test_student_meeting_all_criteria_is_not_at_risk():
    student = StudentRiskInput(
        student_id="s1",
        average_grade=60.0,
        consecutive_missed_assignments=1,
        absences=2,
    )
    result = evaluate_student_risk(student)
    assert result.is_at_risk is False
    assert result.risk_level == "low"
    assert result.reasons == []


def test_student_below_grade_threshold_is_flagged():
    student = StudentRiskInput(student_id="s2", average_grade=59.5)
    result = evaluate_student_risk(student)
    assert result.is_at_risk is True
    assert result.risk_level == "medium"
    assert [r.code for r in result.reasons] == ["LOW_GRADE_AVERAGE"]


def test_student_with_two_consecutive_missed_assignments_is_flagged():
    student = StudentRiskInput(
        student_id="s3",
        average_grade=85.0,
        consecutive_missed_assignments=2,
    )
    result = evaluate_student_risk(student)
    assert result.is_at_risk is True
    assert result.risk_level == "medium"
    assert [r.code for r in result.reasons] == ["CONSECUTIVE_MISSED_ASSIGNMENTS"]


def test_student_with_multiple_flags_or_critical_grade_is_high_risk():
    multi_flag = StudentRiskInput(
        student_id="s4",
        average_grade=55.0,
        consecutive_missed_assignments=2,
        absences=3,
    )
    critical_grade = StudentRiskInput(student_id="s5", average_grade=45.0)

    assert evaluate_student_risk(multi_flag).risk_level == "high"
    assert evaluate_student_risk(critical_grade).risk_level == "high"


def test_custom_thresholds_and_engagement_score():
    thresholds = RiskThresholds(
        min_average_grade=70.0,
        max_consecutive_missed_assignments=3,
        max_absences=5,
        min_engagement_score=50.0,
    )
    student = StudentRiskInput(
        student_id="s6",
        average_grade=75.0,
        engagement_score=40.0,
    )
    result = evaluate_student_risk(student, thresholds=thresholds)
    assert result.is_at_risk is True
    assert [r.code for r in result.reasons] == ["LOW_ENGAGEMENT"]


def test_identify_at_risk_students_filters_and_sorts_high_first():
    students = [
        StudentRiskInput(student_id="ok", average_grade=90.0),
        StudentRiskInput(student_id="med", average_grade=58.0),
        StudentRiskInput(
            student_id="high",
            average_grade=52.0,
            consecutive_missed_assignments=3,
        ),
    ]
    report = identify_at_risk_students(students)
    assert [r.student_id for r in report] == ["high", "med"]