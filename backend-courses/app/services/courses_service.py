"""Business logic for course topics and learning materials."""

from datetime import datetime, timezone
from urllib.parse import urlencode
from uuid import uuid4

from app.data import supabase_client

MATERIALS_BUCKET = "course-materials"


class TopicNotFound(Exception):
    pass


class MaterialUploadError(ValueError):
    pass


def ping() -> dict:
    return {"domain": "courses", "pong": True}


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


def upload_material(
    course_id: str,
    title: str,
    topic_id: str | None,
    file_name: str,
    content_type: str,
    content: bytes,
) -> dict:
    clean_course_id = course_id.strip()
    clean_title = title.strip()
    if not clean_course_id:
        raise MaterialUploadError("Course ID is required")
    if not clean_title:
        raise MaterialUploadError("Material title is required")
    if not content:
        raise MaterialUploadError("The uploaded file is empty")

    clean_topic_id = topic_id.strip() if topic_id else None
    if clean_topic_id:
        topic_query = urlencode(
            {
                "select": "id",
                "id": f"eq.{clean_topic_id}",
                "course_id": f"eq.{clean_course_id}",
            }
        )
        if not supabase_client.select("topics", topic_query):
            raise TopicNotFound

    material_id = str(uuid4())
    extension = file_name.rsplit(".", 1)[-1].lower()
    storage_path = f"{material_id}.{extension}"
    supabase_client.upload_storage_object(
        MATERIALS_BUCKET,
        storage_path,
        content,
        content_type,
    )

    row = {
        "id": material_id,
        "course_id": clean_course_id,
        "topic_id": clean_topic_id,
        "title": clean_title,
        "file_name": file_name,
        "file_url": "",
        "storage_path": storage_path,
        "file_size_bytes": len(content),
        "content_type": content_type,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        rows = supabase_client.insert("materials", row)
        if not rows:
            raise RuntimeError("Supabase did not return the saved material")
    except Exception:
        try:
            supabase_client.delete_storage_object(MATERIALS_BUCKET, storage_path)
        except Exception as cleanup_error:
            raise RuntimeError(
                "Material metadata failed to save and the uploaded object could not be removed"
            ) from cleanup_error
        raise
    return rows[0]
