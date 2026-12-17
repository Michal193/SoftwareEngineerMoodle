"""Business layer for Course Content & Assignments. Add this team's logic here."""

from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import urlencode
from uuid import uuid4

from app.data import supabase_client
from app.services import authorization_service

MATERIAL_DOWNLOAD_TTL_SECONDS = 300


class TopicNotFound(Exception):
    pass


class MaterialNotFound(Exception):
    pass


class InvalidMaterialPath(Exception):
    pass


class StudentNotEnrolled(Exception):
    pass


class InvalidAssignment(Exception):
    pass


def ping() -> dict:
    return {"domain": "courses", "pong": True}


def _require_lecturer_course_access(
    course_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> None:
    if authorization_service.verify_lecturer_course_access(
        lecturer.lecturer_id,
        course_id,
    ) is not True:
        raise authorization_service.LecturerNotAuthorized


def create_topic(
    course_id: str,
    title: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    _require_lecturer_course_access(course_id, lecturer)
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


def assign_material_topic(
    material_id: str,
    topic_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    topic_id = topic_id.strip()
    if not topic_id:
        raise ValueError("Topic ID cannot be empty")

    material_query = urlencode({"select": "*", "id": f"eq.{material_id}"})
    materials = supabase_client.select("materials", material_query)
    if not materials:
        raise MaterialNotFound

    material = materials[0]
    _require_lecturer_course_access(material["course_id"], lecturer)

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


def create_assignment(
    course_id: str,
    assignment: dict,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    _require_lecturer_course_access(course_id, lecturer)

    title = assignment.get("title")
    instructions = assignment.get("instructions")
    due_date = assignment.get("due_date")
    if not isinstance(title, str) or not title.strip():
        raise InvalidAssignment("title must not be blank")
    if not isinstance(instructions, str) or not instructions.strip():
        raise InvalidAssignment("instructions must not be blank")
    if not isinstance(due_date, datetime):
        raise InvalidAssignment("due_date must be a datetime")

    topic_id = assignment.get("topic_id")
    if topic_id is not None and not isinstance(topic_id, str):
        raise InvalidAssignment("topic_id must be a string")

    row = {
        "id": str(uuid4()),
        "course_id": course_id,
        "topic_id": topic_id,
        "title": title.strip(),
        "instructions": instructions.strip(),
        "due_date": due_date.isoformat(),
        "created_by": lecturer.lecturer_id,
    }
    return supabase_client.create_assignment(row)


def create_material_download(
    course_id: str,
    material_id: str,
    student: authorization_service.StudentPrincipal,
) -> dict:
    if authorization_service.verify_student_enrollment(student, course_id) is not True:
        raise StudentNotEnrolled

    material = supabase_client.get_material(material_id, course_id)
    if material is None:
        raise MaterialNotFound

    storage_path = material.get("storage_path") or material.get("file_path")
    if not isinstance(storage_path, str) or not storage_path or storage_path != storage_path.strip():
        raise InvalidMaterialPath

    path_segments = storage_path.split("/")
    if (
        storage_path.startswith("/")
        or "\\" in storage_path
        or any(segment in ("", ".", "..") for segment in path_segments)
        or path_segments[0] == "course-materials"
    ):
        raise InvalidMaterialPath

    file_name = material.get("file_name") or material.get("name") or PurePosixPath(storage_path).name
    if not isinstance(file_name, str) or not file_name.strip():
        raise InvalidMaterialPath

    expires_in = MATERIAL_DOWNLOAD_TTL_SECONDS
    download_url = supabase_client.create_signed_material_url(
        storage_path,
        expires_in,
        student.access_token,
    )
    return {
        "download_url": download_url,
        "file_name": file_name,
        "expires_in": expires_in,
    }
