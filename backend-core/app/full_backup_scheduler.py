"""Dedicated worker: 03:00 Israel time, independent of web-worker count."""
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from app.full_backup_cli import main


def seconds_until_backup(now):
    zone = ZoneInfo('Asia/Jerusalem')
    now = now.astimezone(zone)
    target = now.replace(hour=3, minute=0, second=0, microsecond=0)
    if target <= now:
        target = (now + timedelta(days=1)).replace(
            hour=3, minute=0, second=0, microsecond=0
        )
    return target.timestamp() - now.timestamp()


def run_backup_once():
    if main() != 0:
        print(
            'Backup failed; worker remains active for the next scheduled run.',
            file=sys.stderr,
            flush=True,
        )
        return False
    return True


def run_scheduler():
    run_backup_once()

    while True:
        time.sleep(
            seconds_until_backup(
                datetime.now(ZoneInfo('Asia/Jerusalem'))
            )
        )
        run_backup_once()


if __name__ == '__main__':
    run_scheduler()
