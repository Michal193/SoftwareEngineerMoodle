"""Dedicated worker: 03:00 Israel time, independent of web-worker count."""
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from app.full_backup_cli import main


def seconds_until_backup(now):
    zone = ZoneInfo('Asia/Jerusalem')
    now = now.astimezone(zone)
    target = now.replace(hour=3, minute=0, second=0, microsecond=0)
    if target <= now:
        target = (now + timedelta(days=1)).replace(hour=3, minute=0, second=0, microsecond=0)
    return target.timestamp() - now.timestamp()


if __name__ == '__main__':
    # One immediate run on worker start also demonstrates that credentials work.
    if main() != 0:
        raise SystemExit(1)
    while True:
        time.sleep(seconds_until_backup(datetime.now(ZoneInfo('Asia/Jerusalem'))))
        if main() != 0:
            raise SystemExit(1)
