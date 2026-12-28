"""Business rules for reading the log of grade saves (AB#279, US 115). Read only."""
from datetime import datetime

from app.data import supabase_client
from app.services.authorization_service import AdminPrincipal

DEFAULT_LIMIT = 100
MAX_LIMIT = 500


class InvalidDateRange(ValueError):
    pass


def list_logs(
    admin: AdminPrincipal,
    submission_id: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    before: int | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict:
    if date_from and date_to and date_from >= date_to:
        raise InvalidDateRange

    # The admin's own token is used, so the RLS policy of the table checks her role again.
    rows = supabase_client.select_grade_audit_logs(
        admin.access_token, submission_id, date_from, date_to, before, limit
    )
    # Rows come newest first. To get the next (older) page, send before = next_before.
    return {"rows": rows, "next_before": rows[-1]["id"] if len(rows) == limit else None}
