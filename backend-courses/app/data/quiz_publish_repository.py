"""Data layer for publishing quizzes (AB#270): calls the functions of 202612300004_team1_quiz_publish.sql."""
from datetime import datetime

import httpx

from app.data.supabase_client import SupabaseResponseError, _config


class QuizRequestRefused(Exception):
    """The database refused the request. The text is the message of "raise exception"."""


def _call_function(name: str, params: dict, access_token: str):
    url, key = _config()
    response = httpx.post(
        f"{url}/rest/v1/rpc/{name}",
        json=params,
        headers={"apikey": key, "Authorization": f"Bearer {access_token}"},
        timeout=10,
    )
    try:
        payload = response.json()
    except ValueError as error:
        response.raise_for_status()
        raise SupabaseResponseError("Supabase returned an invalid quiz response") from error
    # P0001 is "raise exception" in our own functions, and 42501 is a missing permission.
    if response.is_error and isinstance(payload, dict) and payload.get("code") in ("P0001", "42501"):
        raise QuizRequestRefused(payload.get("message"))
    response.raise_for_status()
    return payload


def _one_quiz(payload) -> dict:
    if not isinstance(payload, dict) or not payload.get("id"):
        raise SupabaseResponseError("Supabase returned an invalid quiz response")
    return payload


def publish_quiz(
    course_id: str, quiz_id: str, opens_at: datetime, closes_at: datetime, access_token: str
) -> dict:
    return _one_quiz(_call_function("publish_quiz", {
        "p_course_id": course_id,
        "p_quiz_id": quiz_id,
        "p_opens_at": opens_at.isoformat(),
        "p_closes_at": closes_at.isoformat(),
    }, access_token))


def list_published_quizzes(course_id: str, access_token: str) -> list[dict]:
    rows = _call_function("list_published_quizzes", {"p_course_id": course_id}, access_token)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise SupabaseResponseError("Supabase returned an invalid quiz list")
    return rows


def require_open_quiz(course_id: str, quiz_id: str, access_token: str) -> dict:
    return _one_quiz(_call_function(
        "require_open_quiz", {"p_course_id": course_id, "p_quiz_id": quiz_id}, access_token
    ))
