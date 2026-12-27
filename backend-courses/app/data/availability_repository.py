"""Data layer of the availability monitor (AB#280): asks the services, saves to Supabase."""
import httpx

from app.data import supabase_client


def answers(url: str, timeout: float) -> bool:
    """True when the address answers with a success status in time."""
    try:
        # Host: the Vite dev server refuses requests addressed to a name it does not know.
        return httpx.get(url, headers={"Host": "localhost"}, timeout=timeout).is_success
    except httpx.HTTPError:
        return False


def save_checks(results: dict[str, bool]) -> None:
    """Save one round of checks. The database sets the time and ignores a second round in a minute."""
    url, key = supabase_client._config()
    response = httpx.post(
        f"{url}/rest/v1/rpc/record_service_checks",
        json={"p_results": results},
        headers=supabase_client._headers(key),
        timeout=10,
    )
    response.raise_for_status()
