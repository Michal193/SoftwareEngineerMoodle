"""Supabase data/repository layer for 24-hour assignment deadline reminders (US #89 / Task #169).

Uses set-based paginated RPC queries and bulk inserts (zero N+1 queries) to scale
smoothly to 5,000+ students within 1 minute.
"""
from collections.abc import Iterator
from datetime import datetime, timezone
import logging

import httpx

from app.data import supabase_client

logger = logging.getLogger(__name__)

PENDING_REMINDERS_RPC = "get_pending_assignment_reminders"
REMINDER_DELIVERIES_TABLE = "assignment_reminder_deliveries"
REMINDER_DELIVERIES_CONFLICT_TARGET = "assignment_id,student_id,due_date,channel"
DEFAULT_PAGE_SIZE = 1000
MAX_PAGE_SIZE = 5000
DEFAULT_LOG_BATCH_SIZE = 500
RPC_TIMEOUT_SECONDS = 30.0
BULK_INSERT_TIMEOUT_SECONDS = 20.0


class ReminderSourceUnavailable(Exception):
    """Raised when the Supabase RPC or delivery log table has not been migrated yet."""

    def __init__(self, resource: str):
        super().__init__(f"Required reminder database resource is not available: {resource}")
        self.resource = resource


def _is_missing_resource(error: httpx.HTTPStatusError) -> bool:
    if error.response.status_code != 404:
        return False
    try:
        payload = error.response.json()
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("code") in (
        "PGRST202",  # RPC function not found
        "PGRST205",  # Table/view not found in schema cache
        "42883",     # Undefined PostgreSQL function
        "42P01",     # Undefined PostgreSQL table
    )


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def fetch_pending_reminders_page(
    window_start: datetime,
    window_end: datetime,
    *,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> list[dict]:
    """Fetch a single paginated chunk of unsubmitted open-assignment reminders from Supabase.

    # TODO(cross-team): Once backend-courses exposes a bulk internal REST endpoint for
    # upcoming assignments + submissions (US #60) and backend-core exposes bulk student
    # contact lookup, this repository adapter can switch from the Supabase RPC to those
    # REST APIs without modifying the service or scheduler layers.
    """
    safe_limit = max(1, min(int(limit), MAX_PAGE_SIZE))
    safe_offset = max(0, int(offset))

    params = {
        "p_window_start": _ensure_utc(window_start).isoformat(),
        "p_window_end": _ensure_utc(window_end).isoformat(),
        "p_limit": safe_limit,
        "p_offset": safe_offset,
    }
    try:
        rows = supabase_client.rpc(
            PENDING_REMINDERS_RPC,
            params=params,
            timeout=RPC_TIMEOUT_SECONDS,
        )
    except httpx.HTTPStatusError as exc:
        if _is_missing_resource(exc):
            raise ReminderSourceUnavailable(PENDING_REMINDERS_RPC) from exc
        raise

    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"Supabase RPC {PENDING_REMINDERS_RPC} returned an invalid payload")
    return rows


def iter_pending_reminders(
    window_start: datetime,
    window_end: datetime,
    *,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> Iterator[list[dict]]:
    """Yield pages of pending reminder rows until exhausted (set-based, no N+1 queries)."""
    safe_page_size = max(1, min(int(page_size), MAX_PAGE_SIZE))
    offset = 0
    while True:
        page = fetch_pending_reminders_page(
            window_start,
            window_end,
            limit=safe_page_size,
            offset=offset,
        )
        if not page:
            break
        yield page
        if len(page) < safe_page_size:
            break
        offset += len(page)


def record_sent_reminders_bulk(
    deliveries: list[dict],
    *,
    batch_size: int = DEFAULT_LOG_BATCH_SIZE,
) -> int:
    """Persist sent reminder delivery rows in bulk batches with duplicate-safe upsert."""
    if not deliveries:
        return 0

    safe_batch = max(1, min(int(batch_size), MAX_PAGE_SIZE))
    recorded_total = 0

    for start in range(0, len(deliveries), safe_batch):
        chunk = deliveries[start : start + safe_batch]
        try:
            inserted = supabase_client.bulk_insert(
                REMINDER_DELIVERIES_TABLE,
                chunk,
                ignore_duplicates=True,
                on_conflict=REMINDER_DELIVERIES_CONFLICT_TARGET,
                timeout=BULK_INSERT_TIMEOUT_SECONDS,
            )
        except httpx.HTTPStatusError as exc:
            if _is_missing_resource(exc):
                raise ReminderSourceUnavailable(REMINDER_DELIVERIES_TABLE) from exc
            raise

        if not isinstance(inserted, list):
            raise ValueError(
                f"Supabase returned an invalid response for {REMINDER_DELIVERIES_TABLE}"
            )
        recorded_total += len(inserted)

    return recorded_total
