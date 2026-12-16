from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.api.routes import get_current_student
from app.data import supabase_client
from app.services import authorization_service, courses_service, learning_materials

router = APIRouter(prefix="/student", tags=["student courses"])
Student = Annotated[authorization_service.StudentPrincipal, Depends(get_current_student)]


class Course(BaseModel):
    id: str
    title: str


class Material(BaseModel):
    id: str
    title: str
    file_name: str
    topic: Course | None = None


def read_course_data(action, *args):
    try:
        return action(*args)
    except courses_service.StudentNotEnrolled:
        raise HTTPException(403, "Student is not enrolled in this course") from None
    except courses_service.MaterialNotFound:
        raise HTTPException(404, "Material not found") from None
    except learning_materials.UnsupportedMaterial:
        raise HTTPException(415, "The material must be a text file or a PDF with selectable text") from None
    except learning_materials.UnreadableMaterial:
        raise HTTPException(422, "The material could not be read") from None
    except supabase_client.MaterialFileTooLarge:
        raise HTTPException(413, "The material is too large") from None
    except (
        authorization_service.EnrollmentAuthorizationUnavailable, supabase_client.SupabaseNotConfigured,
        supabase_client.SupabaseResponseError, courses_service.InvalidMaterialPath, httpx.HTTPError,
    ):
        raise HTTPException(503, "Course materials unavailable") from None


@router.get("/courses", response_model=list[Course])
def list_courses(student: Student):
    return read_course_data(learning_materials.list_courses, student)


@router.get("/courses/{course_id}/materials", response_model=list[Material])
def list_materials(course_id: str, student: Student):
    return read_course_data(learning_materials.list_materials, course_id, student)


@router.get("/courses/{course_id}/materials/{material_id}/text")
def material_text(course_id: str, material_id: str, student: Student, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return {"text": read_course_data(learning_materials.material_text, course_id, material_id, student)}
