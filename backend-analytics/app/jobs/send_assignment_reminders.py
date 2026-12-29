"""Standalone CLI entrypoint for the daily 24-hour assignment deadline reminder job.

Usage (from backend-analytics/ or inside the backend-analytics Docker container):
    python -m app.jobs.send_assignment_reminders
    python -m app.jobs.send_assignment_reminders --dry-run
    python -m app.jobs.send_assignment_reminders --window-hours 24 --concurrency 100
"""
import argparse
import asyncio
import json
import logging
import sys

from app.services import assignment_reminder_service


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Send 24-hour email reminders for open assignments with upcoming deadlines."
    )
    parser.add_argument(
        "--window-hours",
        type=int,
        default=None,
        help="Lookahead window in hours (defaults to REMINDER_WINDOW_HOURS or 24).",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=None,
        help="Maximum concurrent email sends (defaults to REMINDER_CONCURRENCY or 100).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=None,
        help="Batch size for concurrent dispatch and bulk DB logging.",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=None,
        help="Page size for Supabase RPC pagination.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and validate eligible reminders without sending emails or writing logs.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = build_parser().parse_args(argv)
    try:
        summary = asyncio.run(
            assignment_reminder_service.run_assignment_deadline_reminders(
                window_hours=args.window_hours,
                concurrency=args.concurrency,
                batch_size=args.batch_size,
                page_size=args.page_size,
                dry_run=args.dry_run,
            )
        )
    except ValueError as exc:
        logging.getLogger(__name__).error("Invalid reminder job configuration: %s", exc)
        return 2
    except Exception:
        logging.getLogger(__name__).exception("Assignment reminder job terminated unexpectedly")
        return 1

    # Output aggregate counts only (zero PII, emails, or secrets).
    print(json.dumps(summary.model_dump(mode="json")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
