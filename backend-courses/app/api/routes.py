from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel

from app.data.supabase_client import SupabaseNotConfigured, SupabaseResponseError
from app.services import authorization_service, courses_service

router = APIRouter()

MAX_FILE_SIZE = 25 * 1024 * 1024
UPLOAD_READ_SIZE = 1024 * 1024
ALLOWED_CONTENT_TYPES = {
    ".pdf": {"application/pdf"},
    ".doc": {"application/msword"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    },
    ".ppt": {"application/vnd.ms-powerpoint"},
    ".pptx": {
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    },
    ".xls": {"application/vnd.ms-excel"},
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    },
    ".txt": {"text/plain"},
    ".csv": {"text/csv", "text/plain", "application/vnd.ms-excel"},
}


class TopicResponse(BaseModel):
    id: str
    course_id: str
    title: str
    created_at: datetime


class MaterialResponse(BaseModel):
    id: str
    course_id: str
    topic_id: str | None
    title: str
    file_name: str
    file_url: str
    created_at: datetime


class MaterialDownloadResponse(BaseModel):
    download_url: str
    file_name: str
    expires_in: int


def get_current_student(
    authorization: str | None = Header(default=None),
) -> authorization_service.StudentPrincipal:
    try:
        return authorization_service.authenticate_student(authorization)
    except authorization_service.StudentAuthenticationRequired:
        raise HTTPException(
            status_code=401,
            detail="Student authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except authorization_service.AuthenticationProviderUnavailable:
        raise HTTPException(status_code=503, detail="Student authentication is not configured")


def _download_material(
    course_id: str,
    material_id: str,
    student: authorization_service.StudentPrincipal,
) -> dict:
    try:
        return courses_service.create_material_download(course_id, material_id, student)
    except courses_service.MaterialNotFound:
        raise HTTPException(status_code=404, detail="Material not found")
    except courses_service.InvalidMaterialPath:
        raise HTTPException(status_code=400, detail="Material has an invalid storage path")
    except courses_service.StudentNotEnrolled:
        raise HTTPException(status_code=403, detail="Student is not enrolled in this course")
    except authorization_service.EnrollmentAuthorizationUnavailable:
        raise HTTPException(status_code=503, detail="Course enrollment verification is not configured")
    except SupabaseNotConfigured:
        raise HTTPException(status_code=503, detail="Supabase is not configured")
    except SupabaseResponseError:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid response")
    except httpx.HTTPStatusError:
        raise HTTPException(status_code=502, detail="Supabase request failed")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase")


@router.get("/ping")
def ping():
    return courses_service.ping()


@router.get("/{course_id}/topics", response_model=list[TopicResponse])
def list_topics(course_id: str):
    if not course_id.strip():
        raise HTTPException(status_code=400, detail="Course ID is required")
    try:
        return courses_service.list_topics(course_id)
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Courses storage is not configured") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Failed to fetch course topics") from exc


@router.get("/{course_id}/materials", response_model=list[MaterialResponse])
def list_materials(course_id: str):
    if not course_id.strip():
        raise HTTPException(status_code=400, detail="Course ID is required")
    try:
        return courses_service.list_materials(course_id)
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Courses storage is not configured") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Failed to fetch course materials") from exc


@router.post(
    "/{course_id}/materials",
    response_model=MaterialResponse,
    status_code=201,
)
async def upload_material(
    course_id: str,
    authorization: str | None = Header(default=None),
    title: str = Form(...),
    file: UploadFile = File(...),
    topic_id: str | None = Form(None),
):
    if not course_id.strip():
        raise HTTPException(status_code=400, detail="Course ID is required")
    if not title.strip():
        raise HTTPException(status_code=400, detail="Material title is required")

    file_name = (file.filename or "").strip()
    if not file_name or file_name in {".", ".."}:
        raise HTTPException(status_code=400, detail="A file with a name is required")
    extension = "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    expected_types = ALLOWED_CONTENT_TYPES.get(extension)
    if expected_types is None:
        raise HTTPException(status_code=400, detail="This file type is not allowed")
    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    if content_type not in expected_types:
        raise HTTPException(
            status_code=400,
            detail="The file extension does not match its content type",
        )

    content = bytearray()
    while True:
        chunk = await file.read(UPLOAD_READ_SIZE)
        if not chunk:
            break
        content.extend(chunk)
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail="The file exceeds the 25 MiB limit")
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty")

    try:
        return courses_service.upload_material(
            course_id=course_id,
            title=title,
            topic_id=topic_id,
            file_name=file_name,
            content_type=content_type,
            content=bytes(content),
            authorization=authorization,
        )
    except authorization_service.LecturerAuthenticationRequired as exc:
        raise HTTPException(
            status_code=401,
            detail="Lecturer authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except (
        authorization_service.LecturerAuthenticationUnavailable,
        authorization_service.LecturerAuthorizationUnavailable,
    ) as exc:
        raise HTTPException(status_code=503, detail="Lecturer authorization is not configured") from exc
    except authorization_service.CourseLecturerForbidden as exc:
        raise HTTPException(
            status_code=403,
            detail="Only the course lecturer may upload materials",
        ) from exc
    except courses_service.MaterialUploadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except courses_service.TopicNotFound as exc:
        raise HTTPException(
            status_code=404,
            detail="The selected topic was not found in this course",
        ) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Courses storage is not configured") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Failed to store the uploaded material") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get(
    "/{course_id}/materials/{material_id}/download",
    response_model=MaterialDownloadResponse,
)
def download_material(
    course_id: str,
    material_id: str,
    student: authorization_service.StudentPrincipal = Depends(get_current_student),
):
    return _download_material(course_id, material_id, student)
