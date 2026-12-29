import asyncio
import logging
import os
from datetime import datetime, timezone
from threading import Event

from fastapi.testclient import TestClient
import httpx
import pytest

from app.data import at_risk_repo
from app.data.at_risk_repo import RiskTableUnavailable
from app.main import app
from app.models.at_risk import RiskThresholds, StudentRiskInput
from app.services import at_risk_scanner_service
from app.services.at_risk_service import evaluate_student_risk


def test_run_scan_evaluates_and_persists_risk_for_all_students(monkeypatch):
    students = [
        StudentRiskInput(
            student_id="critical",
            student_name="Low grade",
            average_grade=45,
        ),
        StudentRiskInput(
            student_id="missed",
            student_name="Missed work",
            average_grade=80,
            consecutive_missed_assignments=2,
        ),
        StudentRiskInput(
            student_id="healthy",
            student_name="Healthy",
            average_grade=85,
        ),
    ]
    saved = []
    monkeypatch.setattr(at_risk_repo, "get_student_risk_inputs", lambda: students)
    monkeypatch.setattr(
        at_risk_repo,
        "persist_student_risk_status",
        lambda assessment, ran_at: saved.append((assessment, ran_at)) or True,
    )

    summary = at_risk_scanner_service.run_at_risk_scan()

    assert summary.scanned_count == 3
    assert summary.at_risk_count == 2
    assert summary.high_risk_count == 1
    assert summary.updated_count == 3
    assert summary.ran_at.tzinfo == timezone.utc
    assert {assessment.student_id for assessment, _ in saved} == {
        "critical",
        "missed",
        "healthy",
    }
    assessments = {assessment.student_id: assessment for assessment, _ in saved}
    assert assessments["critical"].is_at_risk is True
    assert assessments["critical"].risk_level == "high"
    assert assessments["missed"].is_at_risk is True
    assert assessments["missed"].risk_level == "medium"
    assert assessments["healthy"].is_at_risk is False
    assert assessments["healthy"].risk_level == "low"
    assert all(ran_at == summary.ran_at for _, ran_at in saved)


def test_run_scan_uses_the_supplied_thresholds(monkeypatch):
    monkeypatch.setattr(
        at_risk_repo,
        "get_student_risk_inputs",
        lambda: [StudentRiskInput(student_id="student-1", average_grade=65)],
    )
    saved = []
    monkeypatch.setattr(
        at_risk_repo,
        "persist_student_risk_status",
        lambda assessment, ran_at: saved.append(assessment) or True,
    )

    summary = at_risk_scanner_service.run_at_risk_scan(
        RiskThresholds(min_average_grade=70)
    )

    assert summary.at_risk_count == 1
    assert saved[0].is_at_risk is True


def test_scan_flags_only_students_who_cross_a_risk_threshold(monkeypatch):
    students = [
        StudentRiskInput(student_id="grade-safe", average_grade=60.01),
        StudentRiskInput(student_id="grade-at-threshold", average_grade=60.0),
        StudentRiskInput(student_id="grade-risk", average_grade=59.99),
        StudentRiskInput(
            student_id="missed-safe",
            consecutive_missed_assignments=1,
        ),
        StudentRiskInput(
            student_id="missed-risk",
            consecutive_missed_assignments=2,
        ),
        StudentRiskInput(student_id="absence-safe", absences=2),
        StudentRiskInput(student_id="absence-risk", absences=3),
    ]
    saved = []
    monkeypatch.setattr(at_risk_repo, "get_student_risk_inputs", lambda: students)
    monkeypatch.setattr(
        at_risk_repo,
        "persist_student_risk_status",
        lambda assessment, ran_at: saved.append((assessment, ran_at)) or True,
    )

    summary = at_risk_scanner_service.run_at_risk_scan()

    assessments = {assessment.student_id: assessment for assessment, _ in saved}
    assert summary.scanned_count == 7
    assert summary.at_risk_count == 3
    assert summary.high_risk_count == 0
    assert summary.updated_count == 7
    assert {
        student_id
        for student_id, assessment in assessments.items()
        if assessment.is_at_risk
    } == {"grade-risk", "missed-risk", "absence-risk"}


def test_repeated_scans_update_status_without_duplicate_rows(monkeypatch):
    students = [
        StudentRiskInput(student_id="student-1", average_grade=45.0),
    ]
    status_rows = {}
    update_calls = []
    insert_calls = []
    monkeypatch.setattr(at_risk_repo, "get_student_risk_inputs", lambda: students)

    def fake_update(table, query, data):
        assert table == at_risk_repo.RISK_STATUSES_TABLE
        update_calls.append((query, data))
        student_id = query.removeprefix("student_id=eq.")
        if student_id not in status_rows:
            return []
        status_rows[student_id].update(data)
        return [dict(status_rows[student_id])]

    def fake_insert(table, row):
        assert table == at_risk_repo.RISK_STATUSES_TABLE
        insert_calls.append(row)
        status_rows[row["student_id"]] = dict(row)
        return [dict(row)]

    monkeypatch.setattr(at_risk_repo.supabase_client, "update", fake_update)
    monkeypatch.setattr(at_risk_repo.supabase_client, "insert", fake_insert)

    first_summary = at_risk_scanner_service.run_at_risk_scan()
    second_summary = at_risk_scanner_service.run_at_risk_scan()

    assert first_summary.updated_count == 1
    assert second_summary.updated_count == 1
    assert len(update_calls) == 2
    assert len(insert_calls) == 1
    assert len(status_rows) == 1
    assert status_rows["student-1"]["is_at_risk"] is True
    assert status_rows["student-1"]["risk_level"] == "high"


def test_empty_scan_returns_zero_counts(monkeypatch):
    monkeypatch.setattr(at_risk_repo, "get_student_risk_inputs", lambda: [])
    monkeypatch.setattr(
        at_risk_repo,
        "persist_student_risk_status",
        lambda *_: pytest.fail("must not persist statuses when there are no students"),
    )

    summary = at_risk_scanner_service.run_at_risk_scan()

    assert summary.scanned_count == 0
    assert summary.at_risk_count == 0
    assert summary.high_risk_count == 0
    assert summary.updated_count == 0


def test_repository_failure_is_logged_and_reraised(monkeypatch, caplog):
    def fail_fetch():
        raise RuntimeError("repository unavailable")

    monkeypatch.setattr(at_risk_repo, "get_student_risk_inputs", fail_fetch)

    with caplog.at_level(logging.ERROR):
        with pytest.raises(RuntimeError, match="repository unavailable"):
            at_risk_scanner_service.run_at_risk_scan()

    assert "At-risk scan failed" in caplog.text


def test_missing_status_table_is_logged_and_scan_continues(monkeypatch, caplog):
    monkeypatch.setattr(
        at_risk_repo,
        "get_student_risk_inputs",
        lambda: [
            StudentRiskInput(student_id="student-1", average_grade=40),
            StudentRiskInput(student_id="student-2", average_grade=50),
        ],
    )
    calls = []

    def missing_status_table(assessment, ran_at):
        calls.append(assessment.student_id)
        raise RiskTableUnavailable(at_risk_repo.RISK_STATUSES_TABLE)

    monkeypatch.setattr(
        at_risk_repo,
        "persist_student_risk_status",
        missing_status_table,
    )

    with caplog.at_level(logging.WARNING):
        summary = at_risk_scanner_service.run_at_risk_scan()

    assert summary.scanned_count == 2
    assert summary.at_risk_count == 2
    assert summary.updated_count == 0
    assert calls == ["student-1"]
    assert "could not be persisted" in caplog.text


def test_missing_input_view_falls_back_to_grade_averages(monkeypatch):
    def fake_select(table, query):
        if table == at_risk_repo.RISK_INPUTS_TABLE:
            request = httpx.Request("GET", "https://example.test/rest/v1/student_risk_inputs")
            response = httpx.Response(
                404,
                json={"code": "PGRST205"},
                request=request,
            )
            raise httpx.HTTPStatusError("missing table", request=request, response=response)
        assert table == "grades"
        assert query == "select=student_id,score"
        return [
            {"student_id": "student-1", "score": 60},
            {"student_id": "student-1", "score": 80},
            {"student_id": "student-2", "score": 50},
        ]

    monkeypatch.setattr(at_risk_repo.supabase_client, "select", fake_select)

    students = at_risk_repo.get_student_risk_inputs()

    assert [(student.student_id, student.average_grade) for student in students] == [
        ("student-1", 70),
        ("student-2", 50),
    ]
    assert all(student.consecutive_missed_assignments == 0 for student in students)


def test_missing_grade_table_returns_empty_input_list(monkeypatch):
    request = httpx.Request("GET", "https://example.test/rest/v1/grades")
    response = httpx.Response(404, json={"code": "PGRST205"}, request=request)

    def fake_select(table, query):
        raise httpx.HTTPStatusError("missing table", request=request, response=response)

    monkeypatch.setattr(at_risk_repo.supabase_client, "select", fake_select)
    monkeypatch.setattr(
        at_risk_repo,
        "RISK_INPUTS_TABLE",
        "missing_risk_inputs",
    )

    assert at_risk_repo.get_student_risk_inputs() == []


def test_persist_status_inserts_missing_rows_and_updates_existing_rows(monkeypatch):
    update_results = iter(([], [{"student_id": "student/1"}]))
    updates = []
    inserts = []

    def fake_update(table, query, data):
        updates.append((table, query, data))
        return next(update_results)

    def fake_insert(table, row):
        inserts.append((table, row))
        return [row]

    monkeypatch.setattr(at_risk_repo.supabase_client, "update", fake_update)
    monkeypatch.setattr(at_risk_repo.supabase_client, "insert", fake_insert)
    assessment = evaluate_student_risk(
        StudentRiskInput(student_id="student/1", average_grade=45)
    )
    ran_at = datetime(2026, 12, 16, tzinfo=timezone.utc)

    assert at_risk_repo.persist_student_risk_status(assessment, ran_at) is True
    assert at_risk_repo.persist_student_risk_status(assessment, ran_at) is True
    assert updates[0][0:2] == (
        at_risk_repo.RISK_STATUSES_TABLE,
        "student_id=eq.student%2F1",
    )
    assert updates[0][2]["risk_level"] == "high"
    assert updates[0][2]["updated_at"] == ran_at.isoformat()
    assert inserts[0][0] == at_risk_repo.RISK_STATUSES_TABLE
    assert inserts[0][1]["student_id"] == "student/1"
    assert inserts[0][1]["is_at_risk"] is True


def test_periodic_scan_task_can_be_cancelled():
    async def verify():
        started = Event()
        finished = Event()

        async def scan_loop(interval_seconds=None):
            started.set()
            try:
                await asyncio.Future()
            finally:
                finished.set()

        original = at_risk_scanner_service.run_periodic_at_risk_scan
        at_risk_scanner_service.run_periodic_at_risk_scan = scan_loop
        try:
            with TestClient(app):
                assert await asyncio.to_thread(started.wait, 2)
        finally:
            at_risk_scanner_service.run_periodic_at_risk_scan = original

        assert finished.is_set()

    old_value = os.environ.get("AT_RISK_SCAN_ENABLED")
    os.environ["AT_RISK_SCAN_ENABLED"] = "true"
    try:
        asyncio.run(verify())
    finally:
        if old_value is None:
            os.environ.pop("AT_RISK_SCAN_ENABLED", None)
        else:
            os.environ["AT_RISK_SCAN_ENABLED"] = old_value


def test_scan_configuration_defaults_and_invalid_values(monkeypatch):
    monkeypatch.delenv("AT_RISK_SCAN_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("AT_RISK_SCAN_ENABLED", raising=False)
    assert at_risk_scanner_service.get_at_risk_scan_interval_seconds() == 3600
    assert at_risk_scanner_service.is_at_risk_scan_enabled() is False

    monkeypatch.setenv("AT_RISK_SCAN_INTERVAL_SECONDS", "invalid")
    assert at_risk_scanner_service.get_at_risk_scan_interval_seconds() == 3600
    monkeypatch.setenv("AT_RISK_SCAN_INTERVAL_SECONDS", "0")
    assert at_risk_scanner_service.get_at_risk_scan_interval_seconds() == 3600
