import pytest
from pydantic import ValidationError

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


@pytest.mark.parametrize(
    (
        "field",
        "value",
        "threshold_overrides",
        "expected_risk",
        "expected_reason",
    ),
    [
        ("average_grade", 59.99, None, True, "LOW_GRADE_AVERAGE"),
        ("average_grade", 60.0, None, False, None),
        ("average_grade", 60.01, None, False, None),
        ("consecutive_missed_assignments", 1, None, False, None),
        (
            "consecutive_missed_assignments",
            2,
            None,
            True,
            "CONSECUTIVE_MISSED_ASSIGNMENTS",
        ),
        (
            "consecutive_missed_assignments",
            3,
            None,
            True,
            "CONSECUTIVE_MISSED_ASSIGNMENTS",
        ),
        ("absences", 2, None, False, None),
        ("absences", 3, None, True, "EXCESSIVE_ABSENCES"),
        ("absences", 4, None, True, "EXCESSIVE_ABSENCES"),
        (
            "engagement_score",
            49.99,
            {"min_engagement_score": 50.0},
            True,
            "LOW_ENGAGEMENT",
        ),
        (
            "engagement_score",
            50.0,
            {"min_engagement_score": 50.0},
            False,
            None,
        ),
        (
            "engagement_score",
            50.01,
            {"min_engagement_score": 50.0},
            False,
            None,
        ),
    ],
)
def test_risk_threshold_boundaries(
    field,
    value,
    threshold_overrides,
    expected_risk,
    expected_reason,
):
    student_values = {
        "average_grade": 85.0,
        "engagement_score": 80.0,
        field: value,
    }
    student = StudentRiskInput(student_id=f"boundary-{field}", **student_values)
    thresholds = RiskThresholds(**(threshold_overrides or {}))

    result = evaluate_student_risk(student, thresholds)

    assert result.is_at_risk is expected_risk
    assert [reason.code for reason in result.reasons] == (
        [expected_reason] if expected_reason else []
    )


@pytest.mark.parametrize(
    ("grade", "expected_risk", "expected_level"),
    [
        (49.99, True, "high"),
        (50.0, True, "medium"),
        (50.01, True, "medium"),
        (59.99, True, "medium"),
        (60.0, False, "low"),
    ],
)
def test_critical_grade_boundary_changes_severity_without_missing_risk(
    grade,
    expected_risk,
    expected_level,
):
    result = evaluate_student_risk(
        StudentRiskInput(student_id="grade-boundary", average_grade=grade)
    )

    assert result.is_at_risk is expected_risk
    assert result.risk_level == expected_level
    assert [reason.code for reason in result.reasons] == (
        ["LOW_GRADE_AVERAGE"] if expected_risk else []
    )


def test_missing_optional_metrics_and_zero_activity_do_not_create_false_alerts():
    students = [
        StudentRiskInput(student_id="missing"),
        StudentRiskInput(
            student_id="none",
            student_name="",
            average_grade=None,
            consecutive_missed_assignments=0,
            absences=0,
            engagement_score=None,
        ),
        StudentRiskInput(
            student_id="active",
            average_grade=100.0,
            consecutive_missed_assignments=0,
            absences=0,
            engagement_score=100.0,
        ),
    ]
    thresholds = RiskThresholds(min_engagement_score=50.0)

    results = [evaluate_student_risk(student, thresholds) for student in students]

    assert [result.is_at_risk for result in results] == [False, False, False]
    assert [result.risk_level for result in results] == ["low", "low", "low"]
    assert all(result.reasons == [] for result in results)


def test_single_critical_and_combined_triggers_are_not_missed():
    critical_grade = StudentRiskInput(
        student_id="critical",
        average_grade=0.0,
        consecutive_missed_assignments=0,
        absences=0,
    )
    combined_triggers = StudentRiskInput(
        student_id="combined",
        average_grade=60.0,
        consecutive_missed_assignments=2,
        absences=3,
    )

    critical_result = evaluate_student_risk(critical_grade)
    combined_result = evaluate_student_risk(combined_triggers)

    assert critical_result.is_at_risk is True
    assert critical_result.risk_level == "high"
    assert [reason.code for reason in critical_result.reasons] == [
        "LOW_GRADE_AVERAGE"
    ]
    assert combined_result.is_at_risk is True
    assert combined_result.risk_level == "high"
    assert [reason.code for reason in combined_result.reasons] == [
        "CONSECUTIVE_MISSED_ASSIGNMENTS",
        "EXCESSIVE_ABSENCES",
    ]


def test_extreme_valid_risk_values_are_flagged():
    student = StudentRiskInput(
        student_id="extreme",
        average_grade=0.0,
        consecutive_missed_assignments=10**9,
        absences=10**9,
        engagement_score=0.0,
    )

    result = evaluate_student_risk(
        student,
        RiskThresholds(min_engagement_score=50.0),
    )

    assert result.is_at_risk is True
    assert result.risk_level == "high"
    assert {reason.code for reason in result.reasons} == {
        "LOW_GRADE_AVERAGE",
        "CONSECUTIVE_MISSED_ASSIGNMENTS",
        "EXCESSIVE_ABSENCES",
        "LOW_ENGAGEMENT",
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("average_grade", ""),
        ("average_grade", -0.01),
        ("average_grade", 100.01),
        ("average_grade", "not-a-grade"),
        ("consecutive_missed_assignments", -1),
        ("consecutive_missed_assignments", 1.5),
        ("absences", -1),
        ("engagement_score", ""),
        ("engagement_score", -0.01),
        ("engagement_score", 100.01),
    ],
)
def test_invalid_risk_input_values_are_rejected(field, value):
    with pytest.raises(ValidationError):
        StudentRiskInput(
            student_id="invalid",
            **{field: value},
        )