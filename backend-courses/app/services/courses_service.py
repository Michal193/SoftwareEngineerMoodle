"""Business layer for Course Content & Assignments. Add this team's logic here."""

from app.data import supabase_client


def ping() -> dict:
    return {"domain": "courses", "pong": True}


def create_topic(course_id: str, title: str) -> dict:
    rows = supabase_client.insert(
        "topics",
        {"course_id": course_id, "title": title},
    )
    if not rows:
        raise RuntimeError("Supabase did not return the created topic")
    return rows[0]
