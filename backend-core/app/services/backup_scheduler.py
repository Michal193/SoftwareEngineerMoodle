"""Runs the backup automatically every night (User Story #111, Task #210).

Settings (from .env, see .env.example):
  BACKUP_SCHEDULE_ENABLED  "true" to turn the nightly backup on (default: off,
                           so 13 laptops don't all run backups during development)
  BACKUP_TIME              time of day, default "03:00"
  BACKUP_TIMEZONE          default "Asia/Jerusalem" (so 03:00 is Israel time, not UTC)
"""
import asyncio
import logging
import os
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.services import backup_service

log = logging.getLogger("uvicorn.error")  # shows up in `docker compose logs`


def is_enabled() -> bool:
    return os.getenv("BACKUP_SCHEDULE_ENABLED", "false").lower() == "true"


def seconds_until_next_run(now: datetime, run_at: time) -> float:
    """How long to sleep until the next run_at. If it already passed today -> tomorrow."""
    target = now.replace(hour=run_at.hour, minute=run_at.minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def backup_loop() -> None:
    """Sleep until BACKUP_TIME, back up, repeat. Runs in the background of the server."""
    run_at = time.fromisoformat(os.getenv("BACKUP_TIME", "03:00"))
    tz = ZoneInfo(os.getenv("BACKUP_TIMEZONE", "Asia/Jerusalem"))
    log.info("Nightly backup scheduled for %s (%s)", run_at.strftime("%H:%M"), tz.key)
    while True:
        await asyncio.sleep(seconds_until_next_run(datetime.now(tz), run_at))
        try:
            # run_backup is regular (blocking) code, so run it in a thread
            result = await asyncio.to_thread(backup_service.run_backup)
            log.info("Nightly backup saved: %s (off-site: %s)", result["file"], result.get("offsite") or "off")
        except Exception as e:  # a failed backup must never crash the server
            log.error("Nightly backup failed: %s", e)
