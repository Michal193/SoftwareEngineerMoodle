"""Data layer: the answer key of a practice, read from Supabase.

DEPENDENCY (task 136, "Design and Create the Question and Answer Database Schema",
not done yet): the table below is an ASSUMPTION about that schema. When task 136
defines the real table and column names, only this file has to change.

    practice_questions(id text, practice_id text, question_text text, correct_answer text)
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
