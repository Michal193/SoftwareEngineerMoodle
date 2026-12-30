"""Data layer for the security log (AB#242, #251, #259). Supabase access only.

There is ONE shared log: public.audit_log (Michal, AB#283, docs/audit-log.md). A blocked
request is a row with action = 'unauthorized_access'.
* write: the database function public.log_unauthorized_access() (migration 202612230001).
  It takes the user from the token (auth.uid()), never from a parameter, and limits the rate.
* read: public.read_audit_log(), through SupabaseAuditRepository (AB#213). It returns every
  kind of row; security_log_service keeps only the unauthorized_access ones.
Both are called with the anon key. service_role is never used.
"""
import httpx

from app.data.audit_repository import SupabaseAuditRepository
from app.data.supabase_client import _config, SupabaseNotConfigured


class SecurityLogUnavailable(Exception):
    """Supabase is not configured, cannot be reached, or refused the row."""


class SupabaseSecurityLogRepository:
    def write(self, access_token: str | None, status_code: int, url_path: str, method: str) -> bool:
        """Record one blocked request. With `access_token` the row carries that user's id;
        without it the row is anonymous. False = the database's rate limit dropped the row."""
        try:
            base, key = _config()
            response = httpx.post(
                f"{base}/rest/v1/rpc/log_unauthorized_access",
                headers={"apikey": key, "Authorization": f"Bearer {access_token or key}",
                         "Content-Type": "application/json"},
                json={"p_status": status_code, "p_path": url_path, "p_method": method},
                timeout=3,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise SecurityLogUnavailable() from None
        if not response.is_success:
            raise SecurityLogUnavailable()
        try:
            return response.json() is True
        except ValueError:
            raise SecurityLogUnavailable() from None

    def read_page(self, access_token: str, limit: int, before: int | None) -> list[dict]:
        """One raw page of audit_log, newest first. Raises AuditLogForbidden / AuditLogUnavailable."""
        return SupabaseAuditRepository().read(access_token, limit, before, None)
