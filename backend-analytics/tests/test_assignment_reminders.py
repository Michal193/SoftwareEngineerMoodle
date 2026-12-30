import asyncio
from datetime import datetime, time, timedelta, timezone
import json
import logging
import os
from threading import Event
from time import monotonic
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import httpx
import pytest

from app.data import assignment_reminders_repo, smtp_client, supabase_client
from app.data.assignment_reminders_repo import ReminderSourceUnavailable
from app.data.smtp_client import SMTPDeliveryError
from app.data.supabase_client import SupabaseNotConfigured
from app.jobs import send_assignment_reminders
from app.main import app
from app.services import assignment_reminder_service

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def _row(
    student_num: int = 1,
    *,
    assignment_id: str = "hw-1",
    course_id: str = "cs101",
    course_name: str = "הנדסת תוכנה",
    assignment_title: str = "מטלה 3",
    due_delta: timedelta = timedelta(hours=18),
    **overrides,
) -> dict:
    base = {
        "student_id": f"00000000-0000-0000-0000-{student_num:012d}",
        "student_email": f"student{student_num}@jct.ac.il",
        "student_name": f"סטודנט {student_num}",
        "course_id": course_id,
        "course_name": course_name,
        "assignment_id": assignment_id,
        "assignment_title": assignment_title,
        "due_date": (NOW + due_delta).isoformat(),
        "assignment_status": "open",
    }
    base.update(overrides)
    return base


def _configure_valid_smtp(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.sendgrid.net")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "apikey")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secret-smtp-password")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "notifications@jct-moodle.ac.il")
    monkeypatch.setenv("SMTP_USE_TLS", "true")


def test_filtering_accuracy_ac1_and_ac3():
    rows = [
        # Eligible open assignment due in 12h
        _row(1, assignment_id="hw-open", due_delta=timedelta(hours=12)),
        # Eligible open assignment due at exact 24h boundary
        _row(2, assignment_id="hw-boundary", due_delta=timedelta(hours=24)),
        # AC #3: already submitted variants
        _row(3, assignment_id="hw-open", already_submitted=True),
        _row(4, assignment_id="hw-open", has_submitted=True),
        _row(5, assignment_id="hw-open", submitted_at=NOW.isoformat()),
        # AC #1: non-open / closed / draft / archived assignments
        _row(6, assignment_id="hw-closed", assignment_status="closed"),
        _row(7, assignment_id="hw-draft", assignment_status="draft"),
        _row(8, assignment_id="hw-archived", assignment_status="archived"),
        _row(9, assignment_id="hw-flag-closed", is_open=False),
        _row(10, assignment_id="hw-flag-archived", is_archived=True),
        # Outside 24h window: due > 24h away, at exact now, and already past
        _row(11, assignment_id="hw-far", due_delta=timedelta(hours=24, seconds=1)),
        _row(12, assignment_id="hw-now", due_delta=timedelta(seconds=0)),
        _row(13, assignment_id="hw-past", due_delta=timedelta(hours=-2)),
        # Opted out of reminder emails
        _row(14, assignment_id="hw-open", email_opted_out=True),
        _row(15, assignment_id="hw-open", email_enabled=False),
        _row(16, assignment_id="hw-open", frequency="none"),
        # Missing / invalid email
        _row(17, assignment_id="hw-open", student_email=""),
        _row(18, assignment_id="hw-open", student_email="not-an-email"),
        _row(19, assignment_id="hw-open", student_email="bad@jct.ac.il\r\nBcc:evil@x.com"),
    ]

    sent: list[dict] = []
    recorded: list[dict] = []

    async def fake_send(**kwargs):
        sent.append(kwargs)

    def fake_record(batch):
        recorded.extend(batch)
        return len(batch)

    summary = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            frontend_base_url="https://moodle.jct.ac.il",
            email_sender=fake_send,
            reminder_fetcher=lambda start, end, page_size=1000: iter([rows]),
            delivery_recorder=fake_record,
        )
    )

    assert summary.scanned_count == len(rows)
    assert summary.eligible_count == 2
    assert summary.sent_count == 2
    assert summary.failed_count == 0
    assert summary.skipped_count == len(rows) - 2
    assert summary.recorded_count == 2
    assert {item["to_email"] for item in sent} == {"student1@jct.ac.il", "student2@jct.ac.il"}
    assert {item["assignment_id"] for item in recorded} == {"hw-open", "hw-boundary"}


def test_email_payload_ac2_renders_real_template_via_email_service(monkeypatch):
    _configure_valid_smtp(monkeypatch)
    monkeypatch.setenv("REMINDER_SCHEDULE_TIMEZONE", "UTC")
    fake_server = MagicMock()
    smtp_ctor = MagicMock()
    smtp_ctor.return_value.__enter__.return_value = fake_server
    monkeypatch.setattr(smtp_client.smtplib, "SMTP", smtp_ctor)

    row = _row(
        1,
        course_id="cs101",
        course_name="הנדסת תוכנה",
        assignment_id="hw3",
        assignment_title="מטלה 3 - התראות",
        student_name="מיכל יעיש",
        due_delta=timedelta(hours=12),
    )

    recorded = []
    summary = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            frontend_base_url="https://moodle.jct.ac.il/",
            reminder_fetcher=lambda start, end, page_size=1000: iter([[row]]),
            delivery_recorder=lambda batch: recorded.extend(batch) or len(batch),
        )
    )

    assert summary.sent_count == 1
    assert summary.failed_count == 0
    assert len(recorded) == 1
    fake_server.send_message.assert_called_once()

    sent_msg = fake_server.send_message.call_args.args[0]
    assert sent_msg["To"] == "student1@jct.ac.il"
    assert "מטלה 3 - התראות" in sent_msg["Subject"]
    plain_part = sent_msg.get_body(preferencelist=("plain",)).get_content()
    html_part = sent_msg.get_body(preferencelist=("html",)).get_content()

    expected_link = "https://moodle.jct.ac.il/courses/cs101/assignments/hw3/submit"
    for body in (plain_part, html_part):
        assert "הנדסת תוכנה" in body
        assert "מטלה 3 - התראות" in body
        assert expected_link in body
        assert "29/12/2026 00:00 UTC" in body


@pytest.mark.parametrize(
    "bad_base,course_id,assignment_id",
    [
        ("javascript:alert(1)", "cs101", "hw1"),
        ("ftp://moodle.jct.ac.il", "cs101", "hw1"),
        ("https://user:pass@moodle.jct.ac.il", "cs101", "hw1"),
        ("https://moodle.jct.ac.il?foo=bar", "cs101", "hw1"),
        ("https://moodle.jct.ac.il\r\nX-Injected: 1", "cs101", "hw1"),
        ("https://moodle.jct.ac.il", "../evil", "hw1"),
        ("https://moodle.jct.ac.il", "cs101", "hw1/../../admin"),
        ("https://moodle.jct.ac.il", "", "hw1"),
    ],
)
def test_build_submission_url_rejects_unsafe_inputs(bad_base, course_id, assignment_id):
    with pytest.raises(ValueError):
        assignment_reminder_service.build_submission_url(
            course_id,
            assignment_id,
            base_url=bad_base,
        )


def test_multipage_offset_pagination_with_stateful_delivery_store_skips_zero_students_and_is_idempotent():
    """Simulates a real OFFSET + NOT EXISTS RPC backed by a mutable deliveries set.

    Proves two guarantees simultaneously:
    1. Fetching all pages before recording deliveries prevents OFFSET drift across pages.
    2. Re-running within the same 24h window sends zero duplicate emails (idempotency),
       while extending due_date allows a fresh reminder for the new deadline.
    """
    total_students = 250
    all_rows = [_row(i, assignment_id="hw-multi") for i in range(1, total_students + 1)]
    sent_delivery_keys: set[tuple[str, str, str, str]] = set()
    page_fetches = 0

    def stateful_offset_fetcher(window_start, window_end, page_size=100):
        nonlocal page_fetches
        offset = 0
        while True:
            page_fetches += 1
            # Re-evaluate NOT EXISTS on EVERY page fetch just like PostgreSQL does!
            remaining = [
                r
                for r in all_rows
                if (r["assignment_id"], r["student_id"], r["due_date"], "email")
                not in sent_delivery_keys
            ]
            page = remaining[offset : offset + page_size]
            if not page:
                break
            yield page
            if len(page) < page_size:
                break
            offset += len(page)

    def stateful_recorder(batch):
        inserted = 0
        for row in batch:
            key = (row["assignment_id"], row["student_id"], row["due_date"], row["channel"])
            if key not in sent_delivery_keys:
                sent_delivery_keys.add(key)
                inserted += 1
        return inserted

    sent_emails: list[str] = []

    async def fake_send(**kwargs):
        sent_emails.append(kwargs["to_email"])

    # Run #1: 3 pages (100 + 100 + 50), batches of 40 -> ALL 250 must be delivered!
    first = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            page_size=100,
            batch_size=40,
            concurrency=50,
            frontend_base_url="https://moodle.jct.ac.il",
            email_sender=fake_send,
            reminder_fetcher=stateful_offset_fetcher,
            delivery_recorder=stateful_recorder,
        )
    )

    assert page_fetches == 3
    assert first.scanned_count == total_students
    assert first.sent_count == total_students
    assert first.recorded_count == total_students
    assert len(set(sent_emails)) == total_students

    # Run #2: Re-running in the same 24h window -> 0 duplicates sent!
    sent_emails.clear()
    second = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            page_size=100,
            batch_size=40,
            concurrency=50,
            frontend_base_url="https://moodle.jct.ac.il",
            email_sender=fake_send,
            reminder_fetcher=stateful_offset_fetcher,
            delivery_recorder=stateful_recorder,
        )
    )
    assert second.scanned_count == 0
    assert second.sent_count == 0
    assert sent_emails == []

    # Deadline extended for student 1 -> student 1 becomes eligible again for the new due_date
    all_rows[0]["due_date"] = (NOW + timedelta(hours=20)).isoformat()
    third = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            page_size=100,
            batch_size=40,
            concurrency=50,
            frontend_base_url="https://moodle.jct.ac.il",
            email_sender=fake_send,
            reminder_fetcher=stateful_offset_fetcher,
            delivery_recorder=stateful_recorder,
        )
    )
    assert third.sent_count == 1
    assert sent_emails == ["student1@jct.ac.il"]


def test_scalability_5000_students_concurrently_under_60_seconds():
    """AC #4: Deliver 5,000 reminders concurrently with bounded concurrency in well under 60s."""
    total_students = 5000
    max_concurrency = 200
    batch_size = 500
    page_size = 1000

    all_rows = [_row(i, assignment_id="hw-scale-5k") for i in range(1, total_students + 1)]

    def paged_fetcher(window_start, window_end, page_size=1000):
        for start in range(0, len(all_rows), page_size):
            yield all_rows[start : start + page_size]

    in_flight = 0
    peak_in_flight = 0
    delivered_recipients: list[str] = []
    bulk_write_calls = 0
    total_logged = 0

    async def fast_async_transport(**kwargs):
        nonlocal in_flight, peak_in_flight
        in_flight += 1
        if in_flight > peak_in_flight:
            peak_in_flight = in_flight
        try:
            await asyncio.sleep(0.002)
            delivered_recipients.append(kwargs["to_email"])
        finally:
            in_flight -= 1

    def bulk_recorder(batch):
        nonlocal bulk_write_calls, total_logged
        bulk_write_calls += 1
        total_logged += len(batch)
        return len(batch)

    t0 = monotonic()
    summary = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            concurrency=max_concurrency,
            batch_size=batch_size,
            page_size=page_size,
            frontend_base_url="https://moodle.jct.ac.il",
            email_sender=fast_async_transport,
            reminder_fetcher=paged_fetcher,
            delivery_recorder=bulk_recorder,
        )
    )
    elapsed = monotonic() - t0

    assert elapsed < 60.0
    assert summary.scanned_count == total_students
    assert summary.eligible_count == total_students
    assert summary.sent_count == total_students
    assert summary.failed_count == 0
    assert summary.skipped_count == 0
    assert summary.recorded_count == total_students
    assert len(set(delivered_recipients)) == total_students
    # Bounded concurrency actually ran concurrently and never exceeded the semaphore limit
    assert 1 < peak_in_flight <= max_concurrency
    # Bulk DB logging: 5,000 / 500 = 10 bulk writes instead of 5,000 individual writes
    assert bulk_write_calls == 10
    assert total_logged == total_students


def test_partial_email_failures_continue_without_marking_failed_students_or_leaking_pii(caplog):
    rows = [_row(i, assignment_id="hw-partial") for i in range(1, 6)]
    recorded: list[dict] = []

    async def flaky_sender(**kwargs):
        if kwargs["to_email"] in ("student2@jct.ac.il", "student4@jct.ac.il"):
            raise SMTPDeliveryError("Failed to send email via SMTP")

    with caplog.at_level(logging.WARNING):
        summary = asyncio.run(
            assignment_reminder_service.run_assignment_deadline_reminders(
                now=NOW,
                frontend_base_url="https://moodle.jct.ac.il",
                email_sender=flaky_sender,
                reminder_fetcher=lambda start, end, page_size=1000: iter([rows]),
                delivery_recorder=lambda batch: recorded.extend(batch) or len(batch),
            )
        )

    assert summary.eligible_count == 5
    assert summary.sent_count == 3
    assert summary.failed_count == 2
    assert summary.recorded_count == 3
    recorded_ids = {r["student_id"] for r in recorded}
    assert recorded_ids == {rows[0]["student_id"], rows[2]["student_id"], rows[4]["student_id"]}
    # Security: never log student email addresses in warning messages
    assert "student2@jct.ac.il" not in caplog.text
    assert "student4@jct.ac.il" not in caplog.text


def test_empty_results_and_supabase_errors_are_handled_gracefully(caplog):
    send_calls = 0

    async def fake_send(**kwargs):
        nonlocal send_calls
        send_calls += 1

    # 1. Empty result set -> clean no-op
    empty_summary = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            email_sender=fake_send,
            reminder_fetcher=lambda start, end, page_size=1000: iter([]),
            delivery_recorder=lambda batch: pytest.fail("must not write on empty scan"),
        )
    )
    assert empty_summary.scanned_count == 0
    assert empty_summary.sent_count == 0
    assert send_calls == 0

    # 2. Missing RPC resource -> graceful skip
    def missing_rpc(start, end, page_size=1000):
        raise ReminderSourceUnavailable("get_pending_assignment_reminders")
        yield  # pragma: no cover

    with caplog.at_level(logging.WARNING):
        missing_summary = asyncio.run(
            assignment_reminder_service.run_assignment_deadline_reminders(
                now=NOW,
                email_sender=fake_send,
                reminder_fetcher=missing_rpc,
            )
        )
    assert missing_summary.sent_count == 0
    assert "skipped" in caplog.text.lower()

    # 3. Supabase network error -> graceful fail without raising
    def network_down(start, end, page_size=1000):
        raise httpx.ConnectError("Cannot connect")
        yield  # pragma: no cover

    error_summary = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            email_sender=fake_send,
            reminder_fetcher=network_down,
        )
    )
    assert error_summary.sent_count == 0

    # 4. Delivery table missing -> emails still sent, warning logged once
    def missing_delivery_table(batch):
        raise ReminderSourceUnavailable("assignment_reminder_deliveries")

    rows = [_row(1), _row(2)]
    sent_without_log = asyncio.run(
        assignment_reminder_service.run_assignment_deadline_reminders(
            now=NOW,
            batch_size=1,
            email_sender=fake_send,
            reminder_fetcher=lambda start, end, page_size=1000: iter([rows]),
            delivery_recorder=missing_delivery_table,
        )
    )
    assert sent_without_log.sent_count == 2
    assert sent_without_log.recorded_count == 0


def test_repository_pagination_and_bulk_upsert_on_conflict(monkeypatch):
    rpc_calls = []

    def fake_rpc(fn_name, params=None, user_token=None, timeout=10):
        rpc_calls.append((fn_name, params, user_token, timeout))
        if params["p_offset"] == 0:
            return [_row(1), _row(2)]
        return [_row(3)]

    monkeypatch.setattr(supabase_client, "rpc", fake_rpc)

    pages = list(
        assignment_reminders_repo.iter_pending_reminders(
            NOW,
            NOW + timedelta(hours=24),
            page_size=2,
        )
    )
    assert [len(p) for p in pages] == [2, 1]
    assert rpc_calls[0][0] == "get_pending_assignment_reminders"
    assert rpc_calls[0][1]["p_limit"] == 2
    assert rpc_calls[0][1]["p_offset"] == 0
    assert rpc_calls[1][1]["p_offset"] == 2

    # Verify PostgREST bulk_insert sends on_conflict + resolution=ignore-duplicates
    posted = []
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "srv-secret-key")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return [{"id": 1}]

    def fake_post(url, json=None, headers=None, timeout=None):
        posted.append((url, json, headers, timeout))
        return FakeResponse()

    monkeypatch.setattr(supabase_client.httpx, "post", fake_post)

    deliveries = [
        {
            "assignment_id": "hw-1",
            "course_id": "cs101",
            "student_id": "00000000-0000-0000-0000-000000000001",
            "due_date": (NOW + timedelta(hours=12)).isoformat(),
            "channel": "email",
            "sent_at": NOW.isoformat(),
        }
    ]
    count = assignment_reminders_repo.record_sent_reminders_bulk(deliveries, batch_size=500)
    assert count == 1
    assert len(posted) == 1
    url, body, headers, _ = posted[0]
    assert url == (
        "https://proj.supabase.co/rest/v1/assignment_reminder_deliveries"
        "?on_conflict=assignment_id,student_id,due_date,channel"
    )
    assert headers["Prefer"] == "resolution=ignore-duplicates,return=representation"
    assert headers["Authorization"] == "Bearer srv-secret-key"
    assert body == deliveries


def test_seconds_until_next_run_handles_dst_transitions_accurately():
    tz = ZoneInfo("Asia/Jerusalem")

    # Spring-forward in Israel (2026-03-27 02:00 -> 03:00): 08:00 on 26th to 08:00 on 27th is 23h
    before_spring = datetime(2026, 3, 26, 8, 0, tzinfo=tz)
    assert assignment_reminder_service.seconds_until_next_run(before_spring, time(8, 0)) == 23 * 3600

    # Fall-back in Israel (2026-10-25 02:00 -> 01:00): 08:00 on 24th to 08:00 on 25th is 25h
    before_fall = datetime(2026, 10, 24, 8, 0, tzinfo=tz)
    assert assignment_reminder_service.seconds_until_next_run(before_fall, time(8, 0)) == 25 * 3600

    # Same-day future time (normal day): 06:30 -> 08:00 = 90 minutes
    morning = datetime(2026, 12, 28, 6, 30, tzinfo=tz)
    assert assignment_reminder_service.seconds_until_next_run(morning, time(8, 0)) == 5400


def test_lifespan_starts_and_cancels_reminder_scheduler_task():
    async def verify():
        started = Event()
        finished = Event()

        async def fake_loop(**kwargs):
            started.set()
            try:
                await asyncio.Future()
            finally:
                finished.set()

        original = assignment_reminder_service.run_scheduled_assignment_reminders
        assignment_reminder_service.run_scheduled_assignment_reminders = fake_loop
        try:
            with TestClient(app):
                assert await asyncio.to_thread(started.wait, 2)
        finally:
            assignment_reminder_service.run_scheduled_assignment_reminders = original

        assert finished.is_set()

    old_val = os.environ.get("REMINDER_JOB_ENABLED")
    os.environ["REMINDER_JOB_ENABLED"] = "true"
    try:
        asyncio.run(verify())
    finally:
        if old_val is None:
            os.environ.pop("REMINDER_JOB_ENABLED", None)
        else:
            os.environ["REMINDER_JOB_ENABLED"] = old_val


def test_http_trigger_enforces_internal_service_key_and_returns_summary(monkeypatch):
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", "test-internal-key-123")
    client = TestClient(app)

    # Missing credentials -> 401
    res_unauth = client.post("/api/analytics/reminders/assignments/run")
    assert res_unauth.status_code == 401

    # Direct user Bearer token -> 403
    res_bearer = client.post(
        "/api/analytics/reminders/assignments/run",
        headers={"Authorization": "Bearer some-student-jwt"},
    )
    assert res_bearer.status_code == 403

    # Wrong internal key -> 403
    res_wrong = client.post(
        "/api/analytics/reminders/assignments/run",
        headers={"X-Internal-Service-Key": "wrong-key"},
    )
    assert res_wrong.status_code == 403

    # Valid internal key -> 200 with aggregate counts only
    monkeypatch.setattr(
        assignment_reminders_repo,
        "iter_pending_reminders",
        lambda start, end, page_size=1000: iter(
            [[_row(1, due_date=(start + timedelta(hours=5)).isoformat())]]
        ),
    )
    res_ok = client.post(
        "/api/analytics/reminders/assignments/run?dry_run=true",
        headers={"X-Internal-Service-Key": "test-internal-key-123"},
    )
    assert res_ok.status_code == 200
    payload = res_ok.json()
    assert payload["eligible_count"] == 1
    assert payload["sent_count"] == 1
    assert payload["recorded_count"] == 0
    assert "student1@jct.ac.il" not in json.dumps(payload)


def test_standalone_cli_dry_run_outputs_json_summary(monkeypatch, capsys):
    monkeypatch.setattr(
        assignment_reminders_repo,
        "iter_pending_reminders",
        lambda start, end, page_size=1000: iter([]),
    )
    exit_code = send_assignment_reminders.main(["--dry-run", "--window-hours", "24"])
    assert exit_code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["scanned_count"] == 0
    assert out["sent_count"] == 0


def test_configuration_defaults_and_invalid_env_fallbacks(monkeypatch):
    for var in (
        "REMINDER_JOB_ENABLED",
        "REMINDER_WINDOW_HOURS",
        "REMINDER_CONCURRENCY",
        "REMINDER_BATCH_SIZE",
        "REMINDER_PAGE_SIZE",
        "REMINDER_INTERVAL_SECONDS",
        "REMINDER_SCHEDULE_TIME",
        "REMINDER_SCHEDULE_TIMEZONE",
    ):
        monkeypatch.delenv(var, raising=False)

    assert assignment_reminder_service.is_reminder_job_enabled() is False
    assert assignment_reminder_service.get_reminder_window_hours() == 24
    assert assignment_reminder_service.get_reminder_concurrency() == 100
    assert assignment_reminder_service.get_reminder_batch_size() == 500
    assert assignment_reminder_service.get_reminder_page_size() == 1000
    assert assignment_reminder_service.get_reminder_interval_seconds() is None
    assert assignment_reminder_service.get_reminder_schedule_time() == time(8, 0)
    assert assignment_reminder_service.get_reminder_schedule_timezone() == ZoneInfo("UTC")

    monkeypatch.setenv("REMINDER_WINDOW_HOURS", "invalid")
    monkeypatch.setenv("REMINDER_CONCURRENCY", "999999")
    monkeypatch.setenv("REMINDER_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("REMINDER_SCHEDULE_TIME", "not-a-time")
    monkeypatch.setenv("REMINDER_SCHEDULE_TIMEZONE", "Mars/Olympus_Mons")

    assert assignment_reminder_service.get_reminder_window_hours() == 24
    assert assignment_reminder_service.get_reminder_concurrency() == 100
    assert assignment_reminder_service.get_reminder_interval_seconds() is None
    assert assignment_reminder_service.get_reminder_schedule_time() == time(8, 0)
    assert assignment_reminder_service.get_reminder_schedule_timezone() == ZoneInfo("UTC")
