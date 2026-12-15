"""Business layer for Course Content & Assignments. Add this team's logic here."""

from datetime import datetime
from pathlib import PurePosixPath
from uuid import uuid4

from app.data import supabase_client
from app.services import authorization_service


MATERIAL_DOWNLOAD_TTL_SECONDS = 300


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


def create_assignment(
    course_id: str,
    assignment: dict,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    has_course_access = authorization_service.verify_lecturer_course_access(
        lecturer.lecturer_id,
        course_id,
    )
    if has_course_access is not True:
        raise authorization_service.LecturerNotAuthorized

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
    if authorization_service.verify_student_enrollment(student.student_id, course_id) is not True:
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
