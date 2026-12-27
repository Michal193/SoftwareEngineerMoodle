"""Run only inside the dedicated backup worker, with server-only credentials."""
import json
import sys
from app.data.full_backup import run_full_backup, BackupUnavailable


def main():
    try:
        result = run_full_backup()
    except Exception:
        # Provider/PG exceptions may contain DSNs, credential paths or personal data.
        print('Backup failed; no completed remote backup was reported.', file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
