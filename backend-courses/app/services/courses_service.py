"""Business layer for Course Content & Assignments. Add this team's logic here."""

from urllib.parse import urlencode

from app.data import supabase_client


class TopicNotFound(Exception):
    pass


class MaterialNotFound(Exception):
    pass


def ping() -> dict:
    return {"domain": "courses", "pong": True}


def create_topic(course_id: str, title: str) -> dict:
    title = title.strip()
    if not title:
        raise ValueError("Topic title cannot be empty")

    existing_topics_query = urlencode(
        {
            "select": "title",
            "course_id": f"eq.{course_id}",
        }
    )
    existing_topics = supabase_client.select("topics", existing_topics_query)
    normalized_title = title.casefold()
    if any(
        str(topic.get("title", "")).strip().casefold() == normalized_title
        for topic in existing_topics
    ):
        raise ValueError("כבר קיים נושא בשם זה בקורס")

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


def list_materials(course_id: str) -> list[dict]:
    query = urlencode(
        {
            "select": "*",
            "course_id": f"eq.{course_id}",
            "order": "created_at.asc",
        }
    )
    return supabase_client.select("materials", query)


def assign_material_topic(material_id: str, topic_id: str) -> dict:
    topic_id = topic_id.strip()
    if not topic_id:
        raise ValueError("Topic ID cannot be empty")

    material_query = urlencode({"select": "*", "id": f"eq.{material_id}"})
    materials = supabase_client.select("materials", material_query)
    if not materials:
        raise MaterialNotFound

    material = materials[0]
    topic_query = urlencode(
        {
            "select": "*",
            "id": f"eq.{topic_id}",
            "course_id": f"eq.{material['course_id']}",
        }
    )
    topics = supabase_client.select("topics", topic_query)
    if not topics:
        raise TopicNotFound

    update_query = urlencode({"id": f"eq.{material_id}"})
    updated_materials = supabase_client.update(
        "materials",
        {"topic_id": topic_id},
        update_query,
    )
    if not updated_materials:
        raise MaterialNotFound
    return updated_materials[0]
