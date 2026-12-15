from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, field_validator

from app.data.supabase_client import SupabaseNotConfigured, SupabaseResponseError
from app.services import authorization_service, courses_service

router = APIRouter()


class MaterialDownloadResponse(BaseModel):
    download_url: str
    file_name: str
    expires_in: int


class AssignmentCreateRequest(BaseModel):
    title: str
    instructions: str
    due_date: datetime
    topic_id: str | None = None

    @field_validator("title", "instructions")
    @classmethod
    def strip_and_require_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class AssignmentResponse(BaseModel):
    id: str
    course_id: str
    topic_id: str | None
    title: str
    instructions: str
    due_date: datetime
    created_by: str | None
    created_at: datetime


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


def get_current_lecturer(
    authorization: str | None = Header(default=None),
) -> authorization_service.LecturerPrincipal:
    try:
        return authorization_service.authenticate_lecturer(authorization)
    except authorization_service.LecturerAuthenticationRequired:
        raise HTTPException(
            status_code=401,
            detail="Lecturer authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except authorization_service.AuthenticationProviderUnavailable:
        raise HTTPException(status_code=503, detail="Lecturer authentication is not configured")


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


def _create_assignment(
    course_id: str,
    assignment: AssignmentCreateRequest,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    try:
        return courses_service.create_assignment(course_id, assignment.model_dump(), lecturer)
    except authorization_service.LecturerNotAuthorized:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course")
    except authorization_service.EnrollmentAuthorizationUnavailable:
        raise HTTPException(status_code=503, detail="Course access verification is not configured")
    except courses_service.InvalidAssignment as exc:
        raise HTTPException(status_code=422, detail=str(exc))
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


@router.post(
    "/{course_id}/assignments",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_assignment(
    course_id: str,
    assignment: AssignmentCreateRequest,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    return _create_assignment(course_id, assignment, lecturer)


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
