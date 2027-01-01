"""Course management for admins: create / update a course and assign its lecturer (AB#246, AB#255).

There is no service layer here on purpose: every rule (active admin, active lecturer) is
enforced by the database functions, in the same transaction as the save."""
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from app.data import course_admin_repository as repository
from app.data.supabase_client import SupabaseNotConfigured, SupabaseResponseError

router = APIRouter(prefix="/admin", tags=["course management"])
bearer = HTTPBearer(auto_error=False)

# code -> (HTTP status, message for the admin). The frontend recognizes the code.
RULES = {
    "LECTURER_INACTIVE": (409, "המרצה שנבחר אינו פעיל ולא ניתן לשבץ אותו לקורס"),
    "LECTURER_NOT_FOUND": (404, "המרצה שנבחר לא נמצא"),
    "COURSE_NOT_FOUND": (404, "הקורס לא נמצא"),
    "MULTIPLE_LECTURERS": (409, "לקורס משובצים כמה מרצים, ולכן אי אפשר להחליף מרצה מהמסך הזה"),
    "INVALID_TITLE": (422, "יש להזין שם קורס באורך של עד 200 תווים"),
}


class LecturerOption(BaseModel):
    id: str
    name: str
    email: str


class CourseLecturer(BaseModel):
    id: str
    name: str
    active: bool


class ManagedCourse(BaseModel):
    id: str
    title: str
    lecturers: list[CourseLecturer]


class CourseSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=300)  # the exact rule (1-200 after trimming) is in the database
    lecturer_id: UUID


class SavedCourse(BaseModel):
    id: str


def access_token(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    if credentials is None:
        raise HTTPException(401, "נדרשת התחברות", headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


def run(action, *args):
    try:
        return action(*args)
    except repository.SessionRejected:
        raise HTTPException(401, "ההתחברות אינה בתוקף", headers={"WWW-Authenticate": "Bearer"}) from None
    except repository.NotAdmin:
        raise HTTPException(403, "רק מנהל מערכת פעיל יכול לנהל קורסים") from None
    except repository.RuleViolation as error:
        if error.code not in RULES:
            raise HTTPException(502, "שירות הקורסים אינו זמין כרגע") from None
        status, message = RULES[error.code]
        raise HTTPException(status, {"code": error.code, "message": message}) from None
    except SupabaseNotConfigured:
        raise HTTPException(503, "שירות הקורסים אינו מוגדר") from None
    except (SupabaseResponseError, httpx.HTTPError):
        raise HTTPException(502, "שירות הקורסים אינו זמין כרגע") from None


@router.get("/lecturers", response_model=list[LecturerOption], summary="List active lecturers")
def list_active_lecturers(token: str = Depends(access_token)):
    return run(repository.list_active_lecturers, token)


@router.get("/courses", response_model=list[ManagedCourse], summary="List all courses with their lecturers")
def list_courses(token: str = Depends(access_token)):
    return run(repository.list_courses, token)


@router.post("/courses", response_model=SavedCourse, status_code=201, summary="Create a course")
def create_course(body: CourseSave, token: str = Depends(access_token)):
    return {"id": run(repository.save_course, token, None, body.title, str(body.lecturer_id))}


@router.put("/courses/{course_id}", response_model=SavedCourse, summary="Update a course")
def update_course(course_id: str, body: CourseSave, token: str = Depends(access_token)):
    return {"id": run(repository.save_course, token, course_id, body.title, str(body.lecturer_id))}
