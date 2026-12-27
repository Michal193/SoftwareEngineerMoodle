"""Take a backup now, from the server's command line (AB#210).

There is no HTTP endpoint for this on purpose: until the admin check exists (AB#240),
only someone with shell access to the server can start a manual backup.

Run inside the backend-core container:
    docker compose exec backend-core python -m app.backup_cli
"""
import sys

import httpx

from app.data.backup_offsite import OffsiteNotConfigured, OffsiteUploadFailed
from app.data.supabase_client import SupabaseNotConfigured
from app.services import backup_service


def main() -> int:
    try:
        result = backup_service.run_backup()
    except SupabaseNotConfigured as e:
        print(f"backup failed: {e}")
        return 1
    except httpx.HTTPError as e:
        print(f"backup failed, cannot read from Supabase: {e}")
        return 1
    except (OffsiteNotConfigured, OffsiteUploadFailed) as e:
        print(f"the local backup file was saved, but the off-site copy failed: {e}")
        return 1
    print(f"backup file: {result['file']}")
    if result.get("offsite"):
        print(f"off-site copy: {result['offsite']}")
    print(f"taken at (UTC): {result['created_at']}")
    for name, count in result["rows_per_table"].items():
        print(f"  {name}: {count} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
