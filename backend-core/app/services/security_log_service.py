"""Business rules for the security log (AB#242, #251, #259). No HTTP framework here.

record_block(): called for every blocked request (401/403). It must NEVER raise and never
change the answer the caller gets: a log that cannot be written is only a warning.
It never stores secrets: only the path (no query string), the method and the status code.
read_log(): picks the blocked requests out of the shared audit log (AB#283) for an admin.
"""
import logging
import re

from app.data.security_log_repository import SecurityLogUnavailable, SupabaseSecurityLogRepository

logger = logging.getLogger("security_log")

LOGGED_STATUSES = (401, 403)
MAX_URL_LENGTH = 200  # the limit of log_unauthorized_access() in the database
LOGGED_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD")
ACTION = "unauthorized_access"
TAG = "SECURITY"
DEFAULT_LIMIT = 100
MAX_LIMIT = 500
PAGE_SIZE = 500   # rows asked from the shared log at once
MAX_PAGES = 10    # so one request never walks over the whole log
# Paths under these prefixes are not "access to a secured page": a wrong password at the
# login form is handled (and counted) by the login lockout, not by this log.
EXCLUDED_PREFIXES = ("/api/core/auth/",)
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


class InvalidQuery(ValueError):
    pass


def get_repository():
    return SupabaseSecurityLogRepository()


def clean_path(path: str) -> str:
    """Path only: no query string or fragment (tokens may travel there), no control characters,
    cut to the length the database accepts."""
    path = (path or "").split("?", 1)[0].split("#", 1)[0]
    return _CONTROL_CHARS.sub("", path)[:MAX_URL_LENGTH]


def should_log(status_code: int, path: str, method: str) -> bool:
    if status_code not in LOGGED_STATUSES or method.upper() not in LOGGED_METHODS:
        return False
    return not path.startswith(EXCLUDED_PREFIXES)


def record_block(status_code: int, path: str, method: str, access_token: str | None = None) -> bool:
    """Write one log row. Returns True if written. Never raises.

    401 means the token was missing or invalid, so it is NOT sent to the database (an invalid
    token would make Supabase refuse the call): the row is anonymous. 403 means the token is
    valid and the database reads the user's id from it."""
    try:
        if not should_log(status_code, path, method):
            return False
        clean = clean_path(path)
        if not clean.startswith("/"):
            return False
        token = access_token if status_code == 403 else None
        if get_repository().write(token, status_code, clean, method.upper()):
            return True
        logger.warning("security log rate limit reached, row dropped")
    except SecurityLogUnavailable:
        logger.warning("security log could not be written (Supabase unavailable)")
    except Exception:  # a log must never break a request
        logger.warning("security log failed unexpectedly")
    return False


def _shape(row: dict) -> dict:
    """audit_log columns -> the fields of the security log screen (#259)."""
    changes = row.get("changes") if isinstance(row.get("changes"), dict) else {}
    return {"id": row["id"], "created_at": row.get("created_at"), "tag": TAG,
            "user_id": row.get("actor_id"), "status_code": changes.get("status"),
            "attempted_url": row.get("path"), "http_method": row.get("method")}


def read_log(token: str, repository, limit: int = DEFAULT_LIMIT, before: int | None = None,
             status_code: int | None = None) -> dict:
    """Newest first. `next_before` is the cursor of the next (older) page, None at the end.

    The shared log also holds profile and status changes, so we read it page by page until
    `limit` blocked requests were found. After MAX_PAGES we stop and return the cursor, so a
    page can hold fewer rows than `limit` (even none) while older rows still exist."""
    if not 1 <= limit <= MAX_LIMIT:
        raise InvalidQuery(f"limit must be between 1 and {MAX_LIMIT}")
    if before is not None and before < 1:
        raise InvalidQuery("before must be a positive id")
    if status_code is not None and status_code not in LOGGED_STATUSES:
        raise InvalidQuery("status_code must be 401 or 403")

    rows = []
    for _ in range(MAX_PAGES):
        page = repository.read_page(token, PAGE_SIZE, before)
        for row in page:
            before = row["id"]
            if row.get("action") != ACTION:
                continue
            shaped = _shape(row)
            if status_code is not None and shaped["status_code"] != status_code:
                continue
            rows.append(shaped)
            if len(rows) == limit:
                at_the_end = len(page) < PAGE_SIZE and row is page[-1]
                return {"rows": rows, "next_before": None if at_the_end else before}
        if len(page) < PAGE_SIZE:
            return {"rows": rows, "next_before": None}
    return {"rows": rows, "next_before": before}
