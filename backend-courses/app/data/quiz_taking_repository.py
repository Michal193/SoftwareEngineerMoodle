"""Data layer for answering quizzes (AB#272): calls the functions of 202612300005_team1_quiz_taking.sql.

They always act for the student whose token is sent.
"""
import httpx

from app.data.quiz_publish_repository import QuizRequestRefused
from app.data.supabase_client import SupabaseResponseError, _config

# Every open quiz saves its answers every 10 seconds, so all requests share open connections.
_client = httpx.Client(timeout=10, limits=httpx.Limits(max_connections=50, max_keepalive_connections=20))


def call_quiz_function(name: str, course_id: str, quiz_id: str, access_token: str, **params) -> dict:
    url, key = _config()
    response = _client.post(
        f"{url}/rest/v1/rpc/{name}",
        json={"p_course_id": course_id, "p_quiz_id": quiz_id, **params},
        headers={"apikey": key, "Authorization": f"Bearer {access_token}"},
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
    if not isinstance(payload, dict):
        raise SupabaseResponseError("Supabase returned an invalid quiz response")
    return payload


def take_quiz(course_id: str, quiz_id: str, access_token: str) -> dict:
    return call_quiz_function("take_quiz", course_id, quiz_id, access_token)


def save_quiz_answers(course_id: str, quiz_id: str, answers: dict[str, str], access_token: str) -> dict:
    return call_quiz_function("save_quiz_answers", course_id, quiz_id, access_token, p_answers=answers)


def submit_quiz(course_id: str, quiz_id: str, answers: dict[str, str], access_token: str) -> dict:
    return call_quiz_function("submit_quiz", course_id, quiz_id, access_token, p_answers=answers)
