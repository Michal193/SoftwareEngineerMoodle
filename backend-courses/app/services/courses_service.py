"""Business layer for Course Content & Assignments. Add this team's logic here."""

from pathlib import PurePosixPath

from app.data import supabase_client
from app.services import authorization_service


MATERIAL_DOWNLOAD_TTL_SECONDS = 300


class MaterialNotFound(Exception):
    pass


class InvalidMaterialPath(Exception):
    pass


class StudentNotEnrolled(Exception):
    pass


def ping() -> dict:
    return {"domain": "courses", "pong": True}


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
