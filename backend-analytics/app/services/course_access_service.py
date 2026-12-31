import os
from urllib.parse import urlparse

import httpx


class CourseAccessVerificationUnavailable(Exception):
    pass


def _service_url(variable_name: str) -> str:
    value = os.getenv(variable_name, "").strip().rstrip("/")
    try:
        parsed = urlparse(value)
        parsed.port
    except ValueError as exc:
        raise CourseAccessVerificationUnavailable from exc
    if (
        not value
        or any(character.isspace() for character in value)
        or "your_" in value.lower()
        or parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise CourseAccessVerificationUnavailable
    return value


def _get_service_json(
    service_url: str,
    endpoint: str,
    user_token: str,
) -> dict | list | None:
    try:
        response = httpx.get(
            f"{service_url}{endpoint}",
            headers={"Authorization": f"Bearer {user_token}"},
            timeout=5,
        )
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise CourseAccessVerificationUnavailable from exc

    if response.status_code in {401, 403}:
        return None
    if response.status_code != 200:
        raise CourseAccessVerificationUnavailable
    try:
        payload = response.json()
    except ValueError as exc:
        raise CourseAccessVerificationUnavailable from exc
    if not isinstance(payload, (dict, list)):
        raise CourseAccessVerificationUnavailable
    return payload


def verify_lecturer_course_access(
    user_id: str,
    course_id: str,
    user_token: str,
) -> bool:
    if not user_id or not course_id or not user_token:
        return False

    core_role = _get_service_json(
        _service_url("CORE_SERVICE_URL"),
        "/api/core/me/role",
        user_token,
    )
    if core_role is None:
        return False
    if not isinstance(core_role, dict) or not isinstance(core_role.get("role"), str):
        raise CourseAccessVerificationUnavailable
    if core_role["role"] != "lecturer":
        return False

    courses = _get_service_json(
        _service_url("COURSES_SERVICE_URL"),
        "/api/courses/mine",
        user_token,
    )
    if courses is None:
        return False
    if not isinstance(courses, list) or any(
        not isinstance(course, dict)
        or not isinstance(course.get("id"), str)
        or not isinstance(course.get("role"), str)
        for course in courses
    ):
        raise CourseAccessVerificationUnavailable
    return any(
        course["id"] == course_id and course["role"] == "lecturer"
        for course in courses
    )
