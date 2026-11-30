"""Business layer for Course Content & Assignments. Add this team's logic here."""

from urllib.parse import urlencode

from app.data import supabase_client


def ping() -> dict:
    return {"domain": "courses", "pong": True}


def create_topic(course_id: str, title: str) -> dict:
    title = title.strip()
    if not title:
        raise ValueError("Topic title cannot be empty")

    rows = supabase_client.insert(
        "topics",
        {"course_id": course_id, "title": title},
    )
    if not rows:
        raise RuntimeError("Supabase did not return the created topic")
    return rows[0]


def list_topics(course_id: str) -> list[dict]:
    query = urlencode(
        {
            "select": "*",
            "course_id": f"eq.{course_id}",
            "order": "created_at.asc",
        }
    )
    return supabase_client.select("topics", query)
