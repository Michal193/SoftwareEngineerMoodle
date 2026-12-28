"""Data layer of the availability monitor (AB#280): asks the services, saves to Supabase."""
import os
import time

import httpx

from app.data import supabase_client

RENEW_BEFORE_SECONDS = 60
_session = {"token": "", "renew_at": 0.0}  # the monitor's login, reused until it is about to expire


def answers(url: str, timeout: float) -> bool:
    """True when the address answers with a success status in time."""
    try:
        # Host: the Vite dev server refuses requests addressed to a name it does not know.
        return httpx.get(url, headers={"Host": "localhost"}, timeout=timeout).is_success
    except httpx.HTTPError:
        return False


def _monitor_token() -> str:
    """Log in as the monitor's own Supabase user. Only this user may record checks."""
    if _session["token"] and time.time() < _session["renew_at"]:
        return _session["token"]

    url, key = supabase_client._config()
    email = os.getenv("AVAILABILITY_MONITOR_EMAIL", "")
    password = os.getenv("AVAILABILITY_MONITOR_PASSWORD", "")
    if not email or not password or "your_" in email or "your_" in password:
        raise supabase_client.SupabaseNotConfigured("The availability monitor's login is missing")

    response = httpx.post(
        f"{url}/auth/v1/token?grant_type=password",
        json={"email": email, "password": password},
        headers={"apikey": key, "Content-Type": "application/json"},
        timeout=10,
    )
    response.raise_for_status()
    login = response.json()
    _session["token"] = login["access_token"]
    _session["renew_at"] = time.time() + login["expires_in"] - RENEW_BEFORE_SECONDS
    return _session["token"]


def save_checks(results: dict[str, bool]) -> None:
    """Save one round of checks. The database sets the time and ignores a second round in a minute."""
    url, key = supabase_client._config()
    response = httpx.post(
        f"{url}/rest/v1/rpc/record_service_checks",
        json={"p_results": results},
        headers={**supabase_client._headers(key), "Authorization": f"Bearer {_monitor_token()}"},
        timeout=10,
    )
    if response.status_code == 401:
        _session["token"] = ""  # the login is no longer valid: log in again next time
    response.raise_for_status()
