"""Data layer for reading the audit log (AB#213). Supabase access only.

The table public.audit_log is locked for every role. The only way in is the database
function public.read_audit_log() (migration 202612190001), which checks inside that the
caller is an active admin. We call it with the caller's OWN access token, never with
service_role, so the database decides who may read.
"""
import httpx

from app.data.supabase_client import _config, SupabaseNotConfigured


class AuditLogForbidden(Exception):
    """The database refused: the caller is not an active admin."""


class AuditLogUnavailable(Exception):
    """Supabase is not configured, cannot be reached, or answered something unexpected."""


class SupabaseAuditRepository:
    def read(self, access_token: str, limit: int, before: int | None, target: str | None) -> list[dict]:
        try:
            url, key = _config()
            response = httpx.post(
                f"{url}/rest/v1/rpc/read_audit_log",
                headers={"apikey": key, "Authorization": f"Bearer {access_token}",
                         "Content-Type": "application/json"},
                json={"p_limit": limit, "p_before": before, "p_target": target},
                timeout=10,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise AuditLogUnavailable() from None
        if response.status_code in (401, 403):
            raise AuditLogForbidden()
        if not response.is_success:
            raise AuditLogUnavailable()
        try:
            rows = response.json()
        except ValueError:
            raise AuditLogUnavailable() from None
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise AuditLogUnavailable()
        return rows
