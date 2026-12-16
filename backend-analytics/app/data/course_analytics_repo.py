from typing import Optional
from urllib.parse import quote

from app.data import supabase_client


def _encode_filter_value(value: str) -> str:
    return quote(str(value), safe="")


def get_course_grades(
    course_id: str,
    user_token: Optional[str] = None,
) -> list[float]:
    encoded_course_id = _encode_filter_value(course_id)
    rows = supabase_client.select(
        "grades",
        query=f"select=score&course_id=eq.{encoded_course_id}",
        user_token=user_token,
    )
    return [float(row["score"]) for row in rows]


def get_course_assignment_count(
    course_id: str,
    user_token: Optional[str] = None,
) -> int:
    encoded_course_id = _encode_filter_value(course_id)
    rows = supabase_client.select(
        "assignments",
        query=f"select=id&course_id=eq.{encoded_course_id}",
        user_token=user_token,
    )
    return len(rows)


def get_enrollment_submission_counts(
    course_id: str,
    user_token: Optional[str] = None,
) -> tuple[int | None, int | None]:
    """Return (enrolled students, submitted student-assignment pairs).

    The enrollment and submission data sources are owned by other service teams
    and are not available in this repository yet.
    """
    return None, None
