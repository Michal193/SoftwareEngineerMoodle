"""Business rules for reading the audit log (AB#213, US 84).

Who may read is decided by the database (only an active admin). Here we only check the
paging values and shape the answer. Nothing here can change the log.
"""
from uuid import UUID

DEFAULT_LIMIT = 100
MAX_LIMIT = 500
FIELDS = ("id", "created_at", "actor_id", "actor_role", "action", "target_user_id", "path", "method", "changes")


class InvalidQuery(ValueError):
    pass


def read_log(token: str, repository, limit: int = DEFAULT_LIMIT,
             before: int | None = None, user_id: str | None = None) -> dict:
    if not 1 <= limit <= MAX_LIMIT:
        raise InvalidQuery(f"limit must be between 1 and {MAX_LIMIT}")
    if before is not None and before < 1:
        raise InvalidQuery("before must be a positive id")
    if user_id is not None:
        try:
            user_id = str(UUID(user_id))
        except ValueError:
            raise InvalidQuery("user_id must be a UUID") from None

    rows = [{name: row.get(name) for name in FIELDS} for row in repository.read(token, limit, before, user_id)]
    # Rows come newest first. To get the next (older) page, send before = next_before.
    next_before = rows[-1]["id"] if len(rows) == limit else None
    return {"rows": rows, "next_before": next_before}
