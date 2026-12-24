"""Supabase access for automated at-risk scans."""
import logging
from datetime import datetime
from urllib.parse import quote

import httpx

from app.data import supabase_client
from app.models.at_risk import StudentRiskAssessment, StudentRiskInput

logger = logging.getLogger(__name__)

RISK_INPUTS_TABLE = "student_risk_inputs"
RISK_STATUSES_TABLE = "student_risk_statuses"


class RiskTableUnavailable(Exception):
    def __init__(self, table: str):
        super().__init__(f"Required table is not available: {table}")
        self.table = table


def _is_missing_table(error: httpx.HTTPStatusError) -> bool:
    if error.response.status_code != 404:
        return False
    try:
        payload = error.response.json()
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("code") in ("PGRST205", "42P01")


def _select(table: str, query: str) -> list[dict]:
    try:
        rows = supabase_client.select(table, query=query)
    except httpx.HTTPStatusError as exc:
        if _is_missing_table(exc):
            raise RiskTableUnavailable(table) from exc
        raise
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"Supabase returned an invalid response for {table}")
    return rows


def _get_risk_inputs_from_grades() -> list[StudentRiskInput]:
    try:
        rows = _select("grades", "select=student_id,score")
    except RiskTableUnavailable:
        logger.warning("Risk scan skipped grade fallback because public.grades is unavailable")
        return []

    scores_by_student: dict[str, list[float]] = {}
    for row in rows:
        student_id = str(row["student_id"])
        scores_by_student.setdefault(student_id, []).append(float(row["score"]))

    return [
        StudentRiskInput(
            student_id=student_id,
            average_grade=sum(scores) / len(scores),
        )
        for student_id, scores in scores_by_student.items()
    ]


def get_student_risk_inputs() -> list[StudentRiskInput]:
    """Fetch complete risk inputs, falling back to grade-only inputs if needed.

    Team-owned submission/attendance sources can be exposed through the
    student_risk_inputs view without changing the scanner's business logic.
    """
    try:
        rows = _select(
            RISK_INPUTS_TABLE,
            "select=student_id,student_name,average_grade,"
            "consecutive_missed_assignments,absences,engagement_score",
        )
    except RiskTableUnavailable:
        logger.warning(
            "Risk input source public.%s is unavailable; using public.grades only",
            RISK_INPUTS_TABLE,
        )
        return _get_risk_inputs_from_grades()
    return [StudentRiskInput.model_validate(row) for row in rows]


def persist_student_risk_status(
    assessment: StudentRiskAssessment,
    ran_at: datetime,
) -> bool:
    """Update an existing status row or insert one for a newly scanned student."""
    student_id = quote(assessment.student_id, safe="")
    status = {
        "is_at_risk": assessment.is_at_risk,
        "risk_level": assessment.risk_level,
        "reasons": [reason.model_dump(mode="json") for reason in assessment.reasons],
        "updated_at": ran_at.isoformat(),
    }

    try:
        updated = supabase_client.update(
            RISK_STATUSES_TABLE,
            query=f"student_id=eq.{student_id}",
            data=status,
        )
    except httpx.HTTPStatusError as exc:
        if _is_missing_table(exc):
            raise RiskTableUnavailable(RISK_STATUSES_TABLE) from exc
        raise
    if not isinstance(updated, list):
        raise ValueError(f"Supabase returned an invalid response for {RISK_STATUSES_TABLE}")
    if updated:
        return True

    row = {"student_id": assessment.student_id, **status}
    try:
        inserted = supabase_client.insert(RISK_STATUSES_TABLE, row)
    except httpx.HTTPStatusError as exc:
        if _is_missing_table(exc):
            raise RiskTableUnavailable(RISK_STATUSES_TABLE) from exc
        raise
    if not isinstance(inserted, list):
        raise ValueError(f"Supabase returned an invalid response for {RISK_STATUSES_TABLE}")
    return bool(inserted)
