"""Data layer: the answer key of a practice, read from Supabase.

DEPENDENCY (task 136, "Design and Create the Question and Answer Database Schema",
not done yet): the table below is an ASSUMPTION about that schema. When task 136
defines the real table and column names, only this file has to change.

    practice_questions(id text, practice_id text, question_text text, correct_answer text)

The access check (can_access_practice) makes a second ASSUMPTION, to be confirmed
with task 136 and with the Core/Courses teams (who owns the enrollment data):

    practices(id text, course_id text)
    enrollments(user_id text, course_id text)

Not allowed (or unknown) always means False: the check fails closed.
"""
from urllib.parse import quote

from app.data import supabase_client

TABLE = "practice_questions"


def get_answer_key(practice_id: str) -> list:
    """Return the questions of one practice: [{id, question_text, correct_answer}]."""
    # quote() makes sure the id cannot add its own filters to the REST query.
    query = (
        "select=id,question_text,correct_answer"
        f"&practice_id=eq.{quote(practice_id, safe='')}"
    )
    return supabase_client.select(TABLE, query)


def can_access_practice(user_id: str, practice_id: str) -> bool:
    """True only if the user is enrolled in the course the practice belongs to."""
    practices = supabase_client.select(
        "practices", f"select=course_id&id=eq.{quote(practice_id, safe='')}"
    )
    if not practices or not practices[0].get("course_id"):
        return False

    enrollments = supabase_client.select(
        "enrollments",
        f"select=user_id&user_id=eq.{quote(user_id, safe='')}"
        f"&course_id=eq.{quote(str(practices[0]['course_id']), safe='')}",
    )
    return bool(enrollments)
