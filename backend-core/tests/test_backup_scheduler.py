"""Tests for the nightly backup timing (Task #210)."""
from datetime import datetime, time
from zoneinfo import ZoneInfo

from app.services.backup_scheduler import is_enabled, seconds_until_next_run

ISRAEL = ZoneInfo("Asia/Jerusalem")
THREE_AM = time(3, 0)


def test_before_3am_runs_later_today():
    now = datetime(2026, 12, 1, 2, 0, tzinfo=ISRAEL)   # 02:00
    assert seconds_until_next_run(now, THREE_AM) == 60 * 60          # 1 hour


def test_after_3am_runs_tomorrow():
    now = datetime(2026, 12, 1, 4, 0, tzinfo=ISRAEL)   # 04:00
    assert seconds_until_next_run(now, THREE_AM) == 23 * 60 * 60     # 23 hours


def test_exactly_3am_waits_a_full_day():
    now = datetime(2026, 12, 1, 3, 0, tzinfo=ISRAEL)   # just ran
    assert seconds_until_next_run(now, THREE_AM) == 24 * 60 * 60


def test_schedule_is_off_by_default(monkeypatch):
    monkeypatch.delenv("BACKUP_SCHEDULE_ENABLED", raising=False)
    assert is_enabled() is False
