"""Private Supabase RPCs for generated practice attempts."""
import os
from uuid import UUID

import httpx


class PracticeStorageUnavailable(Exception):
    pass


class PracticeAccessDenied(Exception):
    pass


class PracticeNotFound(Exception):
    pass


class InvalidAnswers(Exception):
    pass


async def _rpc(name: str, payload: dict):
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_AI_SERVICE_ROLE_KEY", "")
    if not url or not key or url.startswith("your_") or key.startswith("your_"):
        raise PracticeStorageUnavailable
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.post(
                f"{url}/rest/v1/rpc/{name}",
                headers={"apikey": key, "Authorization": f"Bearer {key}"},
                json=payload,
            )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        if status in (403, 404, 422):
            try:
                code = error.response.json().get("code")
            except (ValueError, AttributeError):
                raise PracticeStorageUnavailable from None
            if (status, code) == (403, "PT403"):
                raise PracticeAccessDenied from None
            if (status, code) == (404, "PT404"):
                raise PracticeNotFound from None
            if (status, code) == (422, "PT422"):
                raise InvalidAnswers from None
        raise PracticeStorageUnavailable from None
    except (httpx.HTTPError, ValueError):
        raise PracticeStorageUnavailable from None


async def create_attempt(
    owner: UUID, course_id: str, topic_id: str | None, mode: str, source: str, questions: list[dict],
) -> UUID:
    result = await _rpc("create_practice_attempt", {
        "p_user_id": str(owner),
        "p_course_id": course_id,
        "p_topic_id": topic_id,
        "p_mode": mode,
        "p_source": source,
        "p_questions": questions,
    })
    try:
        return UUID(result)
    except (TypeError, ValueError, AttributeError):
        raise PracticeStorageUnavailable from None


async def submit_attempt(attempt_id: UUID, owner: UUID, answers: list[int | None]) -> dict:
    result = await _rpc("submit_practice_attempt", {
        "p_attempt_id": str(attempt_id), "p_user_id": str(owner), "p_answers": answers,
    })
    if not isinstance(result, dict):
        raise PracticeStorageUnavailable
    return result
