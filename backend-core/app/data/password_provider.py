"""Password authentication adapter. Caller must resolve usernames and enforce lockout."""
import httpx
from app.data.supabase_client import _config, SupabaseNotConfigured
from app.services.auth_service import AuthenticationUnavailable, InvalidCredentials


class SupabasePasswordProvider:
    def authenticate(self, email: str, password: str):
        try:
            url, key = _config()
            response = httpx.post(
                f"{url}/auth/v1/token", params={"grant_type": "password"},
                headers={"apikey": key, "Content-Type": "application/json"},
                json={"email": email, "password": password}, timeout=5,
            )
        except (SupabaseNotConfigured, httpx.HTTPError):
            raise AuthenticationUnavailable() from None
        try:
            data = response.json()
        except ValueError:
            raise AuthenticationUnavailable() from None
        if not isinstance(data, dict):
            raise AuthenticationUnavailable()
        if response.status_code in (400, 401, 422) and data.get("error_code", data.get("code")) == "invalid_credentials":
            raise InvalidCredentials()
        if not response.is_success:
            raise AuthenticationUnavailable()
        user, expires = data.get("user"), data.get("expires_in")
        if (not isinstance(user, dict) or not isinstance(user.get("id"), str) or not user["id"]
                or not isinstance(data.get("access_token"), str) or not data["access_token"]
                or data.get("token_type") != "bearer" or isinstance(expires, bool)
                or not isinstance(expires, int) or expires <= 0):
            raise AuthenticationUnavailable()
        # Role must come from Yael's protected table, never user_metadata.
        return {"access_token": data["access_token"], "token_type": "bearer",
                "expires_in": expires, "user": {"id": user["id"]}}

    def sign_out(self, access_token: str) -> None:
        """Close the session Supabase opened for a login we reject (AB#245). Best effort:
        the token is never returned to the caller, so a failure here gives no access."""
        try:
            url, key = _config()
            httpx.post(f"{url}/auth/v1/logout", params={"scope": "local"},
                       headers={"apikey": key, "Authorization": f"Bearer {access_token}"}, timeout=5)
        except (SupabaseNotConfigured, httpx.HTTPError):
            pass
