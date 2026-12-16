"""Own-profile access using caller JWT and database RLS, never elevated keys."""
import httpx
from app.data.supabase_client import _config, SupabaseNotConfigured
from app.services.profile_service import ProfileUnavailable


class SupabaseProfileRepository:
    def _request(self, method, access_token, user_id, mobile=None):
        try:
            url, key = _config()
            response = httpx.request(
                method, f"{url}/rest/v1/profiles",
                headers={"apikey": key, "Authorization": f"Bearer {access_token}",
                         "Prefer": "return=representation"},
                params={"id": f"eq.{user_id}",
                        "select": "first_name,last_name,national_id,email,mobile_phone"},
                **({"json": {"mobile_phone": mobile or None}} if method == 'PATCH' else {}),
                timeout=5,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise ProfileUnavailable() from None
        if not response.is_success:
            raise ProfileUnavailable()
        try:
            rows = response.json()
        except ValueError:
            raise ProfileUnavailable() from None
        if not isinstance(rows, list) or len(rows) > 1:
            raise ProfileUnavailable()
        if not rows:
            return None
        row = rows[0]
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in
                ('first_name', 'last_name', 'national_id', 'email')):
            raise ProfileUnavailable()
        if row.get('mobile_phone') is not None and not isinstance(row['mobile_phone'], str):
            raise ProfileUnavailable()
        return {"full_name": f"{row['first_name']} {row['last_name']}",
                "national_id": row['national_id'], "academic_email": row['email'],
                "mobile": row.get('mobile_phone') or ''}

    def get_profile(self, access_token: str, user_id: str):
        return self._request('GET', access_token, user_id)

    def update_mobile(self, access_token: str, user_id: str, mobile: str):
        return self._request('PATCH', access_token, user_id, mobile)
