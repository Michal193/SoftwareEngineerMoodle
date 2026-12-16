"""Business layer for Course Content & Assignments. Add this team's logic here."""

from datetime import datetime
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


class InvalidSubmissionQuery(Exception):
    pass


class InvalidSubmissionStoragePath(Exception):
    pass


SUBMISSION_FILE_URL_TTL_SECONDS = 300


def ping() -> dict:
    return {"domain": "courses", "pong": True}


def get_assignment_submissions(
    course_id: str,
    assignment_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> list[dict]:
    if not isinstance(course_id, str) or not course_id.strip():
        raise InvalidSubmissionQuery("course_id must not be blank")
    if not isinstance(assignment_id, str) or not assignment_id.strip():
        raise InvalidSubmissionQuery("assignment_id must not be blank")

    course_id = course_id.strip()
    assignment_id = assignment_id.strip()
    has_course_access = authorization_service.verify_lecturer_course_access(
        lecturer.lecturer_id,
        course_id,
    )
    if has_course_access is not True:
        raise authorization_service.LecturerNotAuthorized

    rows = supabase_client.get_submissions(course_id, assignment_id, lecturer.access_token)
    submissions = []
    for row in rows:
        if row.get("course_id") != course_id or row.get("assignment_id") != assignment_id:
            raise supabase_client.SupabaseResponseError(
                "Supabase returned a submission outside the requested course and assignment"
            )

        submission_id = row.get("id")
        student_id = row.get("student_id")
        student_name = row.get("student_name")
        submitted_at = row.get("submitted_at")
        if (
            not isinstance(submission_id, str)
            or not submission_id.strip()
            or not isinstance(student_id, str)
            or not student_id.strip()
            or not isinstance(student_name, str)
            or not student_name.strip()
            or not isinstance(submitted_at, (str, datetime))
        ):
            raise supabase_client.SupabaseResponseError(
                "Supabase returned an incomplete submission"
            )
        try:
            submitted_at_value = (
                datetime.fromisoformat(submitted_at.replace("Z", "+00:00"))
                if isinstance(submitted_at, str)
                else submitted_at
            )
        except ValueError as exc:
            raise supabase_client.SupabaseResponseError(
                "Supabase returned an invalid submission timestamp"
            ) from exc
        if submitted_at_value.tzinfo is None or submitted_at_value.utcoffset() is None:
            raise supabase_client.SupabaseResponseError(
                "Supabase returned a submission timestamp without a timezone"
            )

        storage_path = row.get("storage_path")
        file_url = None
        if storage_path:
            if (
                not isinstance(storage_path, str)
                or storage_path != storage_path.strip()
                or storage_path.startswith("/")
                or "\\" in storage_path
                or any(segment in ("", ".", "..") for segment in storage_path.split("/"))
                or storage_path.split("/")[0] == "submissions"
            ):
                raise InvalidSubmissionStoragePath
            file_url = supabase_client.create_signed_submission_url(
                storage_path,
                SUBMISSION_FILE_URL_TTL_SECONDS,
                lecturer.access_token,
            )
        elif row.get("file_url"):
            file_url = supabase_client.validate_submission_file_url(row["file_url"])

        file_name = row.get("file_name")
        if file_name is not None and not isinstance(file_name, str):
            raise supabase_client.SupabaseResponseError(
                "Supabase returned an invalid submission file name"
            )

        submissions.append({
            "id": submission_id,
            "assignment_id": assignment_id,
            "course_id": course_id,
            "student_id": student_id,
            "student_name": student_name,
            "file_name": file_name,
            "submitted_at": submitted_at_value,
            "file_url": file_url,
        })
    return submissions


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
