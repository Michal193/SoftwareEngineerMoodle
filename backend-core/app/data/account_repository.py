"""Read the caller's own role and status with her own JWT (profiles RLS: own row only).

Used for the admin check (AB#205/AB#209/AB#212) and for blocking active sessions (AB#215).
No elevated key is needed here."""
import httpx
from app.data.supabase_client import _config, SupabaseNotConfigured
from app.services.user_admin import AccountUnavailable


class SupabaseAccountRepository:
    def own_account(self, access_token: str, user_id: str) -> dict | None:
        try:
            url, key = _config()
            response = httpx.get(
                f"{url}/rest/v1/profiles",
                headers={"apikey": key, "Authorization": f"Bearer {access_token}"},
                params={"id": f"eq.{user_id}", "select": "role,status"},
                timeout=5,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise AccountUnavailable() from None
        if not response.is_success:
            raise AccountUnavailable()
        try:
            rows = response.json()
        except ValueError:
            raise AccountUnavailable() from None
        if not isinstance(rows, list) or len(rows) > 1:
            raise AccountUnavailable()
        if not rows:
            return None
        row = rows[0]
        if not isinstance(row, dict) or not isinstance(row.get("role"), str) \
                or not isinstance(row.get("status"), str):
            raise AccountUnavailable()
        return {"role": row["role"], "status": row["status"]}
