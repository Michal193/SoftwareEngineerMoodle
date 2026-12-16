"""Automated scanning and scheduling for student risk assessments."""
import asyncio
import logging
import os
from datetime import datetime, timezone

from app.data import at_risk_repo
from app.data.at_risk_repo import RiskTableUnavailable
from app.models.at_risk import (
    AtRiskScanSummary,
    RiskThresholds,
    StudentRiskAssessment,
)
from app.services.at_risk_service import DEFAULT_THRESHOLDS, evaluate_student_risk

logger = logging.getLogger(__name__)

DEFAULT_SCAN_INTERVAL_SECONDS = 3600


def is_at_risk_scan_enabled() -> bool:
    value = os.getenv("AT_RISK_SCAN_ENABLED", "false").strip().lower()
    return value in ("1", "true", "yes", "on")


def get_at_risk_scan_interval_seconds() -> int:
    value = os.getenv("AT_RISK_SCAN_INTERVAL_SECONDS", "").strip()
    if not value:
        return DEFAULT_SCAN_INTERVAL_SECONDS
    try:
        interval = int(value)
    except ValueError:
        logger.warning(
            "Invalid AT_RISK_SCAN_INTERVAL_SECONDS; using %s seconds",
            DEFAULT_SCAN_INTERVAL_SECONDS,
        )
        return DEFAULT_SCAN_INTERVAL_SECONDS
    if interval < 1:
        logger.warning(
            "AT_RISK_SCAN_INTERVAL_SECONDS must be positive; using %s seconds",
            DEFAULT_SCAN_INTERVAL_SECONDS,
        )
        return DEFAULT_SCAN_INTERVAL_SECONDS
    return interval


def run_at_risk_scan(
    thresholds: RiskThresholds = DEFAULT_THRESHOLDS,
) -> AtRiskScanSummary:
    ran_at = datetime.now(timezone.utc)
    try:
        students = at_risk_repo.get_student_risk_inputs()
        assessments = [
            evaluate_student_risk(student, thresholds)
            for student in students
        ]

        updated_count = 0
        for assessment in assessments:
            try:
                updated_count += int(
                    at_risk_repo.persist_student_risk_status(assessment, ran_at)
                )
            except RiskTableUnavailable:
                logger.warning(
                    "At-risk statuses could not be persisted because public.%s is unavailable",
                    at_risk_repo.RISK_STATUSES_TABLE,
                )
                break

        return AtRiskScanSummary(
            scanned_count=len(assessments),
            at_risk_count=sum(assessment.is_at_risk for assessment in assessments),
            high_risk_count=sum(
                assessment.risk_level == "high" for assessment in assessments
            ),
            updated_count=updated_count,
            ran_at=ran_at,
        )
    except Exception:
        logger.exception("At-risk scan failed")
        raise


async def run_periodic_at_risk_scan(
    interval_seconds: int | None = None,
) -> None:
    interval = interval_seconds or get_at_risk_scan_interval_seconds()
    while True:
        try:
            await asyncio.to_thread(run_at_risk_scan)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Periodic at-risk scan failed; will retry after the interval")
        await asyncio.sleep(interval)
