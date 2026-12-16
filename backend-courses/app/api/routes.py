from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.data.supabase_client import SupabaseNotConfigured, SupabaseResponseError
from app.services import authorization_service, courses_service

router = APIRouter()


class MaterialDownloadResponse(BaseModel):
    download_url: str
    file_name: str
    expires_in: int


class SubmissionResponse(BaseModel):
    id: str
    assignment_id: str
    course_id: str
    student_id: str
    student_name: str
    file_name: str | None
    submitted_at: datetime
    file_url: str | None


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
    except authorization_service.LecturerNotAuthorized:
        raise HTTPException(status_code=403, detail="A lecturer account is required")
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


def _get_assignment_submissions(
    course_id: str,
    assignment_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> list[dict]:
    try:
        return courses_service.get_assignment_submissions(course_id, assignment_id, lecturer)
    except courses_service.InvalidSubmissionQuery as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except authorization_service.LecturerNotAuthorized:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course")
    except authorization_service.EnrollmentAuthorizationUnavailable:
        raise HTTPException(status_code=503, detail="Course access verification is not configured")
    except courses_service.InvalidSubmissionStoragePath:
        raise HTTPException(status_code=502, detail="Submission has an invalid storage path")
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


@router.get(
    "/{course_id}/assignments/{assignment_id}/submissions",
    response_model=list[SubmissionResponse],
)
def get_assignment_submissions(
    course_id: str,
    assignment_id: str,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    return _get_assignment_submissions(course_id, assignment_id, lecturer)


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
