"""Data layer for course management (AB#246, AB#255): calls the database functions of
migration 202612280002 with the admin's own token. The functions check that she is an
active admin and that the lecturer is active. No service_role key is used."""
import httpx

from app.data.supabase_client import SupabaseResponseError, _config


class SessionRejected(Exception):
    """Missing, invalid or expired access token."""


class NotAdmin(Exception):
    pass


class RuleViolation(Exception):
    """The function refused the change. `code` is one of its fixed codes, e.g. LECTURER_INACTIVE."""
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def call(function: str, access_token: str, params: dict | None = None):
    url, key = _config()
    response = httpx.post(f"{url}/rest/v1/rpc/{function}", json=params or {}, timeout=10,
                          headers={"apikey": key, "Authorization": f"Bearer {access_token}"})
    if response.status_code == 401:
        raise SessionRejected
    if response.status_code == 403:
        raise NotAdmin
    try:
        data = response.json()
    except ValueError as error:
        raise SupabaseResponseError("Invalid answer") from error
    if response.status_code == 400 and isinstance(data, dict) and data.get("code") == "P0001":
        raise RuleViolation(str(data.get("message")))
    response.raise_for_status()
    return data


def list_active_lecturers(access_token: str) -> list[dict]:
    return call("admin_list_active_lecturers", access_token)


def list_courses(access_token: str) -> list[dict]:
    return call("admin_list_courses", access_token)


def save_course(access_token: str, course_id: str | None, title: str, lecturer_id: str) -> str:
    return call("admin_save_course", access_token,
                {"p_course_id": course_id, "p_title": title, "p_lecturer_id": lecturer_id})
