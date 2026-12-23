"""Data layer: send a copy of each backup to a SEPARATE cloud project (Task #210, Story 111).

Why: a backup that lives only on the server is lost together with the server.
Destination (decided with Adi, 23/12): a private Storage bucket in a Supabase
project used only for backups, separate from the app's project and from the test project.

Security, without service_role:
  The backup project has one user, "backup-writer". The Storage policy of the bucket
  (supabase/backup-project/001_backup_bucket.sql) lets her only UPLOAD new files:
  she cannot list, read, overwrite or delete backups. So even if her password leaks,
  nobody can steal or erase the backups with it.

Settings (environment variables of the server only, never in Git):
  BACKUP_OFFSITE             "supabase" to turn this on (default: off, local file only)
  BACKUP_SUPABASE_URL        URL of the backup project
  BACKUP_SUPABASE_KEY        anon (public) key of the backup project
  BACKUP_BUCKET              bucket name, default "backups"
  BACKUP_WRITER_EMAIL        the backup-writer user
  BACKUP_WRITER_PASSWORD     her password
"""
import os

import httpx

TIMEOUT = 30


class OffsiteNotConfigured(Exception):
    """BACKUP_OFFSITE=supabase, but a required setting is missing."""


class OffsiteUploadFailed(Exception):
    """Sign-in or upload to the backup project failed. The message never contains the password."""


def is_enabled() -> bool:
    return os.getenv("BACKUP_OFFSITE", "").lower() == "supabase"


def _settings() -> dict:
    names = {"url": "BACKUP_SUPABASE_URL", "key": "BACKUP_SUPABASE_KEY",
             "email": "BACKUP_WRITER_EMAIL", "password": "BACKUP_WRITER_PASSWORD"}
    values = {field: os.getenv(env, "").strip() for field, env in names.items()}
    missing = [names[f] for f, v in values.items() if not v or v.startswith("your_")]
    if missing:
        raise OffsiteNotConfigured("missing settings: " + ", ".join(missing))
    values["url"] = values["url"].rstrip("/")
    values["bucket"] = os.getenv("BACKUP_BUCKET", "backups").strip() or "backups"
    return values


def _sign_in(s: dict) -> str:
    try:
        r = httpx.post(f"{s['url']}/auth/v1/token", params={"grant_type": "password"},
                       headers={"apikey": s["key"]},
                       json={"email": s["email"], "password": s["password"]}, timeout=TIMEOUT)
    except httpx.HTTPError:
        raise OffsiteUploadFailed("cannot reach the backup project") from None
    if not r.is_success:
        raise OffsiteUploadFailed(f"backup-writer sign-in failed (HTTP {r.status_code})")
    try:
        body = r.json() if r.content else {}
    except ValueError:   # not JSON (e.g. an HTML error page from a proxy)
        raise OffsiteUploadFailed("backup-writer sign-in returned an unexpected answer") from None
    token = body.get("access_token") if isinstance(body, dict) else None
    if not token:
        raise OffsiteUploadFailed("backup-writer sign-in returned no token")
    return token


def upload(content: bytes, file_name: str) -> str:
    """Upload one backup file. Returns where it went, e.g. "supabase://backups/backup_X.json"."""
    s = _settings()
    token = _sign_in(s)
    try:
        r = httpx.post(f"{s['url']}/storage/v1/object/{s['bucket']}/{file_name}",
                       headers={"apikey": s["key"], "Authorization": f"Bearer {token}",
                                "Content-Type": "application/json", "x-upsert": "false"},
                       content=content, timeout=TIMEOUT)
    except httpx.HTTPError:
        raise OffsiteUploadFailed("cannot reach the backup project") from None
    if not r.is_success:
        raise OffsiteUploadFailed(f"upload of {file_name} failed (HTTP {r.status_code})")
    return f"supabase://{s['bucket']}/{file_name}"
