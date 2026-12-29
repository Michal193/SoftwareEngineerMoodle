"""Business logic & daily scheduler for 24-hour assignment deadline reminders (US #89 / Task #169).

Environment variables (loaded exclusively from env, never hardcoded):
  REMINDER_JOB_ENABLED          "true" to run the daily scheduler in FastAPI lifespan (default: "false")
  REMINDER_SCHEDULE_TIME        Daily run time in HH:MM format (default: "08:00")
  REMINDER_SCHEDULE_TIMEZONE    IANA timezone name for daily schedule & due-date display (default: "UTC")
  REMINDER_INTERVAL_SECONDS     Optional positive integer override for interval-based scheduling
  REMINDER_WINDOW_HOURS         Lookahead window in hours (default: 24, range: 1..168)
  REMINDER_FRONTEND_BASE_URL    Base URL for direct submission links (fallback: FRONTEND_BASE_URL,
                                AUTH_REDIRECT_URL, or "http://localhost:3000")
  REMINDER_CONCURRENCY          Max concurrent email deliveries (default: 100, range: 1..500)
  REMINDER_BATCH_SIZE           Batch size for concurrent dispatch & bulk DB writes (default: 500)
  REMINDER_PAGE_SIZE            Page size for paginated Supabase RPC fetches (default: 1000)
"""
import asyncio
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from functools import partial
import inspect
import logging
import os
from time import monotonic
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from app.data import assignment_reminders_repo
from app.data.assignment_reminders_repo import ReminderSourceUnavailable
from app.data.supabase_client import SupabaseNotConfigured
from app.models.assignment_reminder import (
    AssignmentReminderRunSummary,
    PendingAssignmentReminder,
)
from app.services import email_service

logger = logging.getLogger(__name__)

DEFAULT_SCHEDULE_TIME = time(hour=8, minute=0)
DEFAULT_SCHEDULE_TIMEZONE = "UTC"
DEFAULT_WINDOW_HOURS = 24
DEFAULT_CONCURRENCY = 100
DEFAULT_BATCH_SIZE = 500
DEFAULT_PAGE_SIZE = 1000
DEFAULT_FRONTEND_BASE_URL = "http://localhost:3000"

MAX_WINDOW_HOURS = 168
MAX_CONCURRENCY = 500
MAX_BATCH_SIZE = 2000
MAX_PAGE_SIZE = 5000

OPEN_ASSIGNMENT_STATUSES = frozenset({"open", "published", "active"})


def is_reminder_job_enabled() -> bool:
    value = os.getenv("REMINDER_JOB_ENABLED", "false").strip().lower()
    return value in ("1", "true", "yes", "on")


def _parse_positive_int_env(
    env_var: str,
    default: int,
    *,
    minimum: int = 1,
    maximum: int,
) -> int:
    raw = os.getenv(env_var, "").strip()
    if not raw:
        return default
    try:
        parsed = int(raw)
    except ValueError:
        logger.warning("Invalid %s; using default %s", env_var, default)
        return default
    if parsed < minimum or parsed > maximum:
        logger.warning(
            "%s must be between %s and %s; using default %s",
            env_var,
            minimum,
            maximum,
            default,
        )
        return default
    return parsed


def get_reminder_window_hours() -> int:
    return _parse_positive_int_env(
        "REMINDER_WINDOW_HOURS",
        DEFAULT_WINDOW_HOURS,
        minimum=1,
        maximum=MAX_WINDOW_HOURS,
    )


def get_reminder_concurrency() -> int:
    return _parse_positive_int_env(
        "REMINDER_CONCURRENCY",
        DEFAULT_CONCURRENCY,
        minimum=1,
        maximum=MAX_CONCURRENCY,
    )


def get_reminder_batch_size() -> int:
    return _parse_positive_int_env(
        "REMINDER_BATCH_SIZE",
        DEFAULT_BATCH_SIZE,
        minimum=1,
        maximum=MAX_BATCH_SIZE,
    )


def get_reminder_page_size() -> int:
    return _parse_positive_int_env(
        "REMINDER_PAGE_SIZE",
        DEFAULT_PAGE_SIZE,
        minimum=1,
        maximum=MAX_PAGE_SIZE,
    )


def get_reminder_interval_seconds() -> int | None:
    raw = os.getenv("REMINDER_INTERVAL_SECONDS", "").strip()
    if not raw:
        return None
    try:
        parsed = int(raw)
    except ValueError:
        logger.warning("Invalid REMINDER_INTERVAL_SECONDS; falling back to daily schedule")
        return None
    if parsed < 1:
        logger.warning("REMINDER_INTERVAL_SECONDS must be positive; falling back to daily schedule")
        return None
    return parsed


def get_reminder_schedule_time() -> time:
    raw = os.getenv("REMINDER_SCHEDULE_TIME", "").strip()
    if not raw:
        return DEFAULT_SCHEDULE_TIME
    try:
        parsed = time.fromisoformat(raw)
    except ValueError:
        logger.warning(
            "Invalid REMINDER_SCHEDULE_TIME; using default %s",
            DEFAULT_SCHEDULE_TIME.strftime("%H:%M"),
        )
        return DEFAULT_SCHEDULE_TIME
    return parsed.replace(tzinfo=None)


def get_reminder_schedule_timezone() -> ZoneInfo:
    raw = os.getenv("REMINDER_SCHEDULE_TIMEZONE", DEFAULT_SCHEDULE_TIMEZONE).strip()
    if not raw:
        return ZoneInfo(DEFAULT_SCHEDULE_TIMEZONE)
    try:
        return ZoneInfo(raw)
    except ZoneInfoNotFoundError:
        logger.warning(
            "Invalid REMINDER_SCHEDULE_TIMEZONE; using default %s",
            DEFAULT_SCHEDULE_TIMEZONE,
        )
        return ZoneInfo(DEFAULT_SCHEDULE_TIMEZONE)


def _validate_base_url(base_url: str) -> str:
    if not isinstance(base_url, str):
        raise ValueError("Frontend base URL must be a string")
    if "\r" in base_url or "\n" in base_url or "\x00" in base_url:
        raise ValueError("Frontend base URL must not contain control characters")
    cleaned = base_url.strip().rstrip("/")
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise ValueError("Frontend base URL must be a valid http(s) URL without whitespace")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise ValueError("Frontend base URL must use http:// or https:// with a valid hostname")
    if parsed.username or parsed.password:
        raise ValueError("Frontend base URL must not embed credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("Frontend base URL must not contain query parameters or fragments")
    return cleaned


def get_frontend_base_url() -> str:
    for env_var in ("REMINDER_FRONTEND_BASE_URL", "FRONTEND_BASE_URL", "AUTH_REDIRECT_URL"):
        candidate = os.getenv(env_var, "").strip()
        if candidate:
            return _validate_base_url(candidate)
    return DEFAULT_FRONTEND_BASE_URL


def _validate_path_segment(value: str, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    cleaned = value.strip()
    if (
        not cleaned
        or cleaned in (".", "..")
        or any(ch in cleaned for ch in ("/", "\\", "\r", "\n", "\x00"))
    ):
        raise ValueError(f"{field_name} contains unsafe path characters")
    return cleaned


def build_submission_url(
    course_id: str,
    assignment_id: str,
    *,
    base_url: str | None = None,
) -> str:
    """Construct and validate a direct link to the assignment submission page.

    # TODO(frontend-courses): Align path segments if frontend introduces a dedicated
    # assignment submission URL route different from /courses/<course_id>/assignments/<assignment_id>/submit.
    """
    validated_base = _validate_base_url(base_url if base_url is not None else get_frontend_base_url())
    safe_course = quote(_validate_path_segment(course_id, "course_id"), safe="")
    safe_assignment = quote(_validate_path_segment(assignment_id, "assignment_id"), safe="")
    relative_path = f"/courses/{safe_course}/assignments/{safe_assignment}/submit"
    full_url = f"{validated_base}{relative_path}"
    # Reuse email_service URL guard so the constructed link always matches email template rules.
    return email_service._validate_submission_url(full_url)


def _ensure_utc(value: datetime | str) -> datetime:
    if isinstance(value, str):
        normalized = value.strip()
        if normalized.endswith("Z"):
            normalized = f"{normalized[:-1]}+00:00"
        parsed = datetime.fromisoformat(normalized)
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise ValueError("due_date must be a datetime or ISO-8601 string")

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_due_date_for_email(due_date: datetime, display_tz: ZoneInfo | None = None) -> str:
    tz = display_tz or get_reminder_schedule_timezone()
    localized = _ensure_utc(due_date).astimezone(tz)
    tz_label = localized.tzname() or tz.key
    return localized.strftime(f"%d/%m/%Y %H:%M {tz_label}")


def _is_valid_email(value: object) -> bool:
    if not isinstance(value, str):
        return False
    if "\r" in value or "\n" in value:
        return False
    cleaned = value.strip()
    return (
        bool(cleaned)
        and len(cleaned) <= email_service.MAX_EMAIL_LENGTH
        and bool(email_service._EMAIL_REGEX.match(cleaned))
    )


def _validate_candidate(
    raw: PendingAssignmentReminder | dict,
    window_start: datetime,
    window_end: datetime,
) -> PendingAssignmentReminder | None:
    """Validate and enforce all AC #1-#3 eligibility rules as defense-in-depth."""
    if isinstance(raw, PendingAssignmentReminder):
        data = raw.model_dump()
    elif isinstance(raw, dict):
        data = raw
    else:
        return None

    # AC #3: Strictly exclude students who have already submitted.
    if (
        bool(data.get("already_submitted"))
        or bool(data.get("has_submitted"))
        or data.get("submitted_at") is not None
    ):
        return None

    # Respect notification opt-out preferences.
    if (
        bool(data.get("email_opted_out"))
        or data.get("email_enabled") is False
        or str(data.get("frequency") or "").strip().lower() == "none"
    ):
        return None

    # AC #1: Exclude closed/draft/archived/non-open assignments.
    if data.get("is_open") is False or data.get("is_archived") is True:
        return None
    raw_status = data.get("assignment_status", data.get("status"))
    if raw_status is not None and str(raw_status).strip():
        if str(raw_status).strip().lower() not in OPEN_ASSIGNMENT_STATUSES:
            return None

    # Validate UTC deadline window: strictly upcoming and within window (now < due_date <= now + 24h).
    try:
        due_utc = _ensure_utc(data["due_date"])
    except (KeyError, ValueError, TypeError):
        return None
    if not (window_start < due_utc <= window_end):
        return None

    student_email = data.get("student_email")
    if not _is_valid_email(student_email):
        return None

    try:
        candidate = PendingAssignmentReminder(
            student_id=str(data["student_id"]).strip(),
            student_email=str(student_email).strip(),
            student_name=(
                str(data["student_name"]).strip()
                if isinstance(data.get("student_name"), str) and data["student_name"].strip()
                else None
            ),
            course_id=str(data["course_id"]).strip(),
            course_name=str(data["course_name"]).strip(),
            assignment_id=str(data["assignment_id"]).strip(),
            assignment_title=str(data["assignment_title"]).strip(),
            due_date=due_utc,
            assignment_status=(
                str(raw_status).strip().lower()
                if raw_status is not None and str(raw_status).strip()
                else "open"
            ),
            is_open=True,
            is_archived=False,
            already_submitted=False,
            email_opted_out=False,
        )
    except (KeyError, ValueError, TypeError):
        return None

    if not (
        candidate.student_id
        and candidate.course_id
        and candidate.course_name
        and candidate.assignment_id
        and candidate.assignment_title
    ):
        return None

    return candidate


def _is_async_callable(fn: Callable) -> bool:
    return inspect.iscoroutinefunction(fn) or inspect.iscoroutinefunction(
        getattr(fn, "__call__", None)
    )


def _next_page_from_iterator(iterator) -> list[dict] | None:
    try:
        return next(iterator)
    except StopIteration:
        return None


async def run_assignment_deadline_reminders(
    *,
    now: datetime | None = None,
    window_hours: int | None = None,
    concurrency: int | None = None,
    batch_size: int | None = None,
    page_size: int | None = None,
    frontend_base_url: str | None = None,
    dry_run: bool = False,
    email_sender: Callable | None = None,
    reminder_fetcher: Callable[..., Iterable[list[dict]]] | None = None,
    delivery_recorder: Callable[[list[dict]], int] | None = None,
) -> AssignmentReminderRunSummary:
    """Scan open assignments due within 24 hours and concurrently send reminder emails.

    Scales to 5,000+ students within 1 minute using paginated set-based Supabase queries,
    bounded async concurrency, and bulk delivery logging for idempotency.
    """
    started = monotonic()
    window_start = _ensure_utc(now) if now is not None else datetime.now(timezone.utc)
    hours = window_hours if window_hours is not None else get_reminder_window_hours()
    if not isinstance(hours, int) or hours < 1 or hours > MAX_WINDOW_HOURS:
        raise ValueError(f"window_hours must be an integer between 1 and {MAX_WINDOW_HOURS}")

    window_end = window_start + timedelta(hours=hours)
    max_concurrency = concurrency if concurrency is not None else get_reminder_concurrency()
    if not isinstance(max_concurrency, int) or max_concurrency < 1 or max_concurrency > MAX_CONCURRENCY:
        raise ValueError(f"concurrency must be an integer between 1 and {MAX_CONCURRENCY}")

    effective_batch_size = batch_size if batch_size is not None else get_reminder_batch_size()
    if (
        not isinstance(effective_batch_size, int)
        or effective_batch_size < 1
        or effective_batch_size > MAX_BATCH_SIZE
    ):
        raise ValueError(f"batch_size must be an integer between 1 and {MAX_BATCH_SIZE}")

    effective_page_size = page_size if page_size is not None else get_reminder_page_size()
    if (
        not isinstance(effective_page_size, int)
        or effective_page_size < 1
        or effective_page_size > MAX_PAGE_SIZE
    ):
        raise ValueError(f"page_size must be an integer between 1 and {MAX_PAGE_SIZE}")

    validated_base_url = _validate_base_url(
        frontend_base_url if frontend_base_url is not None else get_frontend_base_url()
    )
    display_tz = get_reminder_schedule_timezone()

    sender = email_sender or email_service.send_assignment_reminder_email
    fetcher = reminder_fetcher or assignment_reminders_repo.iter_pending_reminders
    recorder = delivery_recorder or assignment_reminders_repo.record_sent_reminders_bulk

    scanned_count = 0
    eligible_count = 0
    sent_count = 0
    failed_count = 0
    skipped_count = 0
    recorded_count = 0
    seen_keys: set[tuple[str, str, str]] = set()
    delivery_log_unavailable = False

    # Phase 1: Drain, validate, and deduplicate ALL pages before mutating
    # assignment_reminder_deliveries. Mutating mid-pagination would shrink the
    # NOT EXISTS result set and cause OFFSET pagination to skip subsequent rows.
    candidates: list[PendingAssignmentReminder] = []
    pages_iterable = fetcher(window_start, window_end, page_size=effective_page_size)
    page_iterator = iter(pages_iterable)

    while True:
        try:
            page = await asyncio.to_thread(_next_page_from_iterator, page_iterator)
        except (ReminderSourceUnavailable, SupabaseNotConfigured) as exc:
            logger.warning("Assignment reminder scan skipped: %s", exc)
            break
        except (httpx.HTTPError, ValueError) as exc:
            logger.error(
                "Assignment reminder scan failed while fetching from Supabase (%s)",
                type(exc).__name__,
            )
            break

        if page is None:
            break

        for raw_row in page:
            scanned_count += 1
            candidate = _validate_candidate(raw_row, window_start, window_end)
            if candidate is None:
                skipped_count += 1
                continue

            dedup_key = (
                candidate.assignment_id,
                candidate.student_id,
                candidate.due_date.isoformat(),
            )
            if dedup_key in seen_keys:
                skipped_count += 1
                continue
            seen_keys.add(dedup_key)

            eligible_count += 1
            candidates.append(candidate)

    # Phase 2: Dispatch emails concurrently in bounded batches and bulk-record deliveries.
    sender_is_async = _is_async_callable(sender)
    semaphore = asyncio.Semaphore(max_concurrency)
    executor: ThreadPoolExecutor | None = (
        None
        if (sender_is_async or dry_run or not candidates)
        else ThreadPoolExecutor(max_workers=max_concurrency)
    )

    async def _dispatch_one(
        candidate: PendingAssignmentReminder,
    ) -> tuple[PendingAssignmentReminder, bool]:
        try:
            submission_url = build_submission_url(
                candidate.course_id,
                candidate.assignment_id,
                base_url=validated_base_url,
            )
            formatted_due = format_due_date_for_email(candidate.due_date, display_tz=display_tz)
        except ValueError as exc:
            logger.warning(
                "Skipping reminder with invalid payload for assignment_id=%s (%s)",
                candidate.assignment_id,
                type(exc).__name__,
            )
            return candidate, False

        if dry_run:
            return candidate, True

        kwargs = {
            "to_email": candidate.student_email,
            "student_name": candidate.student_name,
            "course_name": candidate.course_name,
            "assignment_title": candidate.assignment_title,
            "due_date": formatted_due,
            "submission_url": submission_url,
        }

        async with semaphore:
            try:
                if sender_is_async:
                    await sender(**kwargs)
                else:
                    loop = asyncio.get_running_loop()
                    await loop.run_in_executor(executor, partial(sender, **kwargs))
                return candidate, True
            except Exception as exc:
                # Never log email addresses, credentials, or raw SMTP secrets.
                logger.warning(
                    "Failed to send assignment reminder for assignment_id=%s (%s)",
                    candidate.assignment_id,
                    type(exc).__name__,
                )
                return candidate, False

    async def _flush_batch(batch: list[PendingAssignmentReminder]) -> None:
        nonlocal sent_count, failed_count, recorded_count, delivery_log_unavailable
        if not batch:
            return

        results = await asyncio.gather(*(_dispatch_one(item) for item in batch))
        now_iso = datetime.now(timezone.utc).isoformat()
        sent_rows: list[dict] = []

        for candidate, ok in results:
            if ok:
                sent_count += 1
                sent_rows.append(
                    {
                        "assignment_id": candidate.assignment_id,
                        "course_id": candidate.course_id,
                        "student_id": candidate.student_id,
                        "due_date": candidate.due_date.isoformat(),
                        "channel": "email",
                        "sent_at": now_iso,
                    }
                )
            else:
                failed_count += 1

        if sent_rows and not dry_run and not delivery_log_unavailable:
            try:
                recorded_count += int(await asyncio.to_thread(recorder, sent_rows))
            except ReminderSourceUnavailable as exc:
                delivery_log_unavailable = True
                logger.warning(
                    "Reminder deliveries could not be persisted because %s is unavailable",
                    exc.resource,
                )
            except (SupabaseNotConfigured, httpx.HTTPError, ValueError) as exc:
                logger.error(
                    "Bulk delivery logging failed for %s sent reminders (%s)",
                    len(sent_rows),
                    type(exc).__name__,
                )

    try:
        for start in range(0, len(candidates), effective_batch_size):
            await _flush_batch(candidates[start : start + effective_batch_size])
    finally:
        if executor is not None:
            executor.shutdown(wait=True)

    return AssignmentReminderRunSummary(
        window_start=window_start,
        window_end=window_end,
        scanned_count=scanned_count,
        eligible_count=eligible_count,
        sent_count=sent_count,
        failed_count=failed_count,
        skipped_count=skipped_count,
        recorded_count=recorded_count,
        duration_seconds=round(monotonic() - started, 4),
        ran_at=window_start,
    )


def seconds_until_next_run(now: datetime, run_at: time) -> float:
    """Calculate exact elapsed UTC seconds until the next daily run_at time (DST-safe)."""
    now_utc = _ensure_utc(now)
    target = now.replace(
        hour=run_at.hour,
        minute=run_at.minute,
        second=run_at.second,
        microsecond=0,
    )
    if _ensure_utc(target) <= now_utc:
        target = target + timedelta(days=1)
    return max(0.0, (_ensure_utc(target) - now_utc).total_seconds())


async def run_scheduled_assignment_reminders(
    *,
    interval_seconds: int | None = None,
    schedule_time: time | None = None,
    schedule_tz: ZoneInfo | None = None,
) -> None:
    """Background daily scheduler loop for FastAPI lifespan (cancels cleanly on shutdown)."""
    effective_interval = (
        interval_seconds if interval_seconds is not None else get_reminder_interval_seconds()
    )
    run_at = schedule_time or get_reminder_schedule_time()
    tz = schedule_tz or get_reminder_schedule_timezone()

    if effective_interval is not None:
        logger.info(
            "Assignment deadline reminder scheduler enabled (interval=%ss)",
            effective_interval,
        )
    else:
        logger.info(
            "Assignment deadline reminder scheduler enabled (daily at %s %s)",
            run_at.strftime("%H:%M"),
            tz.key,
        )

    while True:
        sleep_seconds = (
            float(effective_interval)
            if effective_interval is not None
            else seconds_until_next_run(datetime.now(tz), run_at)
        )
        await asyncio.sleep(sleep_seconds)
        try:
            summary = await run_assignment_deadline_reminders()
            logger.info(
                "Assignment reminder run finished: eligible=%s sent=%s failed=%s skipped=%s duration=%.2fs",
                summary.eligible_count,
                summary.sent_count,
                summary.failed_count,
                summary.skipped_count,
                summary.duration_seconds,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Scheduled assignment reminder run failed; will retry on the next schedule"
            )
