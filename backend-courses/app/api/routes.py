from datetime import datetime

import httpx
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, StrictBool, field_validator, model_validator

from app.data.supabase_client import (
    SupabaseDependencyUnavailable,
    SupabaseNotConfigured,
    SupabaseResponseError,
)
from app.services import authorization_service, courses_service

router = APIRouter()

MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_SUBMISSION_SIZE = 5 * 1024 * 1024  # the largest file that backend-ai can review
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
EMPTY_TOPIC_TITLE_DETAIL = "חובה להזין שם לנושא"
EMPTY_TOPIC_ID_DETAIL = "חובה לבחור נושא תקין"
TOPIC_NOT_FOUND_DETAIL = "הנושא המבוקש לא נמצא"
MATERIAL_NOT_FOUND_DETAIL = "חומר הלימוד לא נמצא"


class MyCourseResponse(BaseModel):
    id: str
    title: str
    role: str


class TopicCreate(BaseModel):
    title: str


class TopicResponse(BaseModel):
    id: str
    course_id: str
    title: str
    created_at: datetime


class TopicAssignment(BaseModel):
    topic_id: str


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


class SubmissionResponse(BaseModel):
    id: str
    assignment_id: str
    course_id: str
    student_id: str
    student_name: str
    file_name: str | None
    submitted_at: datetime
    file_url: str | None


class SubmissionDownloadResponse(BaseModel):
    download_url: str
    file_name: str
    expires_in: int


class SubmissionReceipt(BaseModel):
    submission_id: str
    course_id: str
    assignment_id: str
    file_name: str
    file_size_bytes: int
    content_type: str
    submitted_at: datetime
    status: str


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
    guidelines_file_name: str | None = None
    guidelines_content_type: str | None = None
    guidelines_file_size_bytes: int | None = None


class QuizOptionCreate(BaseModel):
    option_text: str
    is_correct: StrictBool = False

    @field_validator("option_text")
    @classmethod
    def strip_and_require_option_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("option_text must not be blank")
        return value


class QuizQuestionCreate(BaseModel):
    question_text: str
    options: list[QuizOptionCreate] = Field(min_length=2)

    @field_validator("question_text")
    @classmethod
    def strip_and_require_question_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question_text must not be blank")
        return value

    @model_validator(mode="after")
    def require_one_correct_option(self):
        if sum(option.is_correct for option in self.options) != 1:
            raise ValueError("each question needs exactly one correct option")
        return self


class QuizCreateRequest(BaseModel):
    title: str
    questions: list[QuizQuestionCreate] = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def strip_and_require_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title must not be blank")
        return value


class QuizOptionResponse(BaseModel):
    id: str
    question_id: str
    option_text: str
    is_correct: bool
    position: int
    created_at: datetime


class QuizQuestionResponse(BaseModel):
    id: str
    quiz_id: str
    question_text: str
    position: int
    created_at: datetime
    options: list[QuizOptionResponse]


class QuizPublishState(BaseModel):
    """A new quiz is a draft: not published and without dates (AB#270)."""
    is_published: bool = False
    opens_at: datetime | None = None
    closes_at: datetime | None = None
    published_at: datetime | None = None
    results_published: bool = False  # AB#274


class QuizResponse(QuizPublishState):
    id: str
    course_id: str
    title: str
    created_by: str
    created_at: datetime
    questions: list[QuizQuestionResponse]


class QuizSummaryResponse(QuizPublishState):
    id: str
    course_id: str
    title: str
    created_by: str
    created_at: datetime


class AssignmentGuidelinesDownloadResponse(BaseModel):
    download_url: str
    file_name: str
    expires_in: int


async def _read_validated_upload(file: UploadFile, max_size: int, limit_text: str) -> tuple[str, str, bytes]:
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
        if len(content) > max_size:
            raise HTTPException(status_code=413, detail=f"The file exceeds the {limit_text} limit")
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty")
    return file_name, content_type, bytes(content)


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


def get_current_user(
    authorization: str | None = Header(default=None),
) -> authorization_service.UserPrincipal:
    """Any signed-in user. The role inside a course is checked separately."""
    try:
        return authorization_service.authenticate_user(authorization)
    except authorization_service.StudentAuthenticationRequired:
        raise HTTPException(
            status_code=401,
            detail="Authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except authorization_service.AuthenticationProviderUnavailable:
        raise HTTPException(status_code=503, detail="Authentication is not configured")


def get_current_submission_reader(
    authorization: str | None = Header(default=None),
) -> authorization_service.LecturerPrincipal | authorization_service.StudentPrincipal:
    try:
        return authorization_service.authenticate_submission_reader(authorization)
    except authorization_service.LecturerAuthenticationRequired:
        raise HTTPException(
            status_code=401,
            detail="User authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except authorization_service.LecturerNotAuthorized:
        raise HTTPException(status_code=403, detail="User is not authorized to access submissions")
    except authorization_service.AuthenticationProviderUnavailable:
        raise HTTPException(status_code=503, detail="User authentication is not configured")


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
    except courses_service.TopicNotFound:
        raise HTTPException(status_code=404, detail=TOPIC_NOT_FOUND_DETAIL)
    except SupabaseNotConfigured:
        raise HTTPException(status_code=503, detail="Supabase is not configured")
    except SupabaseResponseError:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid response")
    except httpx.HTTPStatusError:
        raise HTTPException(status_code=502, detail="Supabase request failed")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase")


def _create_quiz(
    course_id: str,
    quiz: QuizCreateRequest,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    try:
        return courses_service.create_quiz(course_id, quiz.model_dump(), lecturer)
    except authorization_service.LecturerNotAuthorized as exc:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course access verification is not configured") from exc
    except courses_service.InvalidQuiz as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Supabase is not configured") from exc
    except (SupabaseResponseError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=502, detail="Failed to create quiz in Supabase") from exc


def _read_quiz(action, *args):
    try:
        return action(*args)
    except authorization_service.LecturerNotAuthorized as exc:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course access verification is not configured") from exc
    except courses_service.QuizNotFound as exc:
        raise HTTPException(status_code=404, detail="Quiz not found") from exc
    except courses_service.InvalidQuiz as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Supabase is not configured") from exc
    except (SupabaseResponseError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=502, detail="Failed to read quiz data from Supabase") from exc


def _get_assignment_submissions(
    course_id: str,
    assignment_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> list[dict]:
    try:
        return courses_service.get_assignment_submissions(
            course_id,
            assignment_id,
            lecturer,
        )
    except courses_service.InvalidSubmissionQuery as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except authorization_service.LecturerNotAuthorized as exc:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course access verification is not configured") from exc
    except courses_service.InvalidSubmissionStoragePath as exc:
        raise HTTPException(status_code=502, detail="Submission has an invalid storage path") from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Supabase is not configured") from exc
    except SupabaseResponseError as exc:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid response") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Supabase request failed") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase") from exc


def _download_submission(
    submission_id: str,
    reader: authorization_service.LecturerPrincipal | authorization_service.StudentPrincipal,
) -> dict:
    try:
        return courses_service.create_submission_download(submission_id, reader)
    except courses_service.InvalidSubmissionQuery as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except courses_service.SubmissionNotFound as exc:
        raise HTTPException(status_code=404, detail="Submission not found") from exc
    except authorization_service.LecturerNotAuthorized as exc:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course access verification is not configured") from exc
    except courses_service.StudentNotEnrolled as exc:
        raise HTTPException(status_code=403, detail="Student is not enrolled in this course") from exc
    except courses_service.InvalidSubmissionStoragePath as exc:
        raise HTTPException(status_code=502, detail="Submission has an invalid storage path") from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Supabase is not configured") from exc
    except SupabaseResponseError as exc:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid response") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Supabase request failed") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase") from exc


def _read_assignment(action, *args):
    try:
        return action(*args)
    except courses_service.NotCourseMember:
        raise HTTPException(status_code=403, detail="User is not a member of this course")
    except courses_service.AssignmentNotFound:
        raise HTTPException(status_code=404, detail="Assignment not found")
    except courses_service.AssignmentGuidelinesNotFound:
        raise HTTPException(status_code=404, detail="Assignment has no guidelines file")
    except courses_service.InvalidAssignmentGuidelinesPath:
        raise HTTPException(status_code=400, detail="Assignment guidelines have an invalid storage path")
    except authorization_service.EnrollmentAuthorizationUnavailable:
        raise HTTPException(status_code=503, detail="Course access verification is not configured")
    except SupabaseNotConfigured:
        raise HTTPException(status_code=503, detail="Supabase is not configured")
    except SupabaseResponseError:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid response")
    except httpx.HTTPStatusError:
        raise HTTPException(status_code=502, detail="Supabase request failed")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase")


@router.get(
    "/ping",
    summary="Check the courses service",
    description="Verify that the courses domain service is reachable.",
)
def ping():
    """Return a simple courses-domain health response."""
    return courses_service.ping()


@router.get(
    "/mine",
    response_model=list[MyCourseResponse],
    summary="List my courses",
    description="List the signed-in user's courses, with her role in each one.",
    responses={
        401: {"description": "Authentication is required"},
        502: {"description": "Supabase could not return the courses"},
        503: {"description": "Supabase is not configured"},
    },
)
def list_my_courses(
    user: authorization_service.UserPrincipal = Depends(get_current_user),
):
    """Return the courses of the signed-in user."""
    try:
        return courses_service.list_my_courses(user)
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (SupabaseResponseError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=502, detail="Failed to fetch courses from Supabase") from exc


@router.post(
    "/{course_id}/materials",
    response_model=MaterialResponse,
    status_code=201,
)
async def upload_material(
    course_id: str,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
    title: str = Form(...),
    file: UploadFile = File(...),
    topic_id: str | None = Form(None),
):
    if not course_id.strip():
        raise HTTPException(status_code=400, detail="Course ID is required")
    if not title.strip():
        raise HTTPException(status_code=400, detail="Material title is required")

    file_name, content_type, content = await _read_validated_upload(file, MAX_FILE_SIZE, "25 MiB")

    try:
        return courses_service.upload_material(
            course_id=course_id,
            title=title,
            topic_id=topic_id,
            file_name=file_name,
            content_type=content_type,
            content=content,
            lecturer=lecturer,
        )
    except authorization_service.LecturerNotAuthorized as exc:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course authorization is not configured") from exc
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


@router.post(
    "/{course_id}/topics",
    response_model=TopicResponse,
    status_code=201,
    summary="Create a course topic",
    description="Create a topic for a course using a non-empty title.",
    responses={
        400: {"description": "The title is empty or already exists in the course"},
        401: {"description": "Lecturer authentication is required"},
        403: {"description": "The lecturer is not authorized for this course"},
        502: {"description": "Supabase could not create the topic"},
        503: {"description": "Supabase or lecturer authorization is not configured"},
    },
)
def create_topic(
    course_id: str,
    topic: TopicCreate,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    """Create and return a topic belonging to the specified course."""
    title = topic.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail=EMPTY_TOPIC_TITLE_DETAIL)

    try:
        return courses_service.create_topic(course_id, title, lecturer)
    except authorization_service.LecturerNotAuthorized as exc:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course authorization is not configured") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to create topic in Supabase",
        ) from exc


@router.get(
    "/{course_id}/topics",
    response_model=list[TopicResponse],
    summary="List course topics",
    description="List all topics for a course, ordered by creation time.",
    responses={
        401: {"description": "Authentication is required"},
        403: {"description": "The user is not a member of this course"},
        502: {"description": "Supabase could not return the topics"},
        503: {"description": "Supabase is not configured"},
    },
)
def list_topics(
    course_id: str,
    user: authorization_service.UserPrincipal = Depends(get_current_user),
):
    """Return the topics associated with the specified course."""
    try:
        return courses_service.list_topics(course_id, user)
    except courses_service.NotCourseMember as exc:
        raise HTTPException(status_code=403, detail="User is not a member of this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course authorization is not configured") from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to fetch topics from Supabase",
        ) from exc


@router.get(
    "/{course_id}/materials",
    response_model=list[MaterialResponse],
    summary="List course materials",
    description="List all materials for a course, ordered by creation time.",
    responses={
        401: {"description": "Authentication is required"},
        403: {"description": "The user is not a member of this course"},
        502: {"description": "Supabase could not return the materials"},
        503: {"description": "Supabase is not configured"},
    },
)
def list_materials(
    course_id: str,
    user: authorization_service.UserPrincipal = Depends(get_current_user),
):
    """Return the learning materials associated with the specified course."""
    try:
        return courses_service.list_materials(course_id, user)
    except courses_service.NotCourseMember as exc:
        raise HTTPException(status_code=403, detail="User is not a member of this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course authorization is not configured") from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to fetch materials from Supabase",
        ) from exc


@router.patch(
    "/materials/{material_id}/topic",
    response_model=MaterialResponse,
    summary="Assign a topic to a material",
    description="Assign an existing course topic to a material when the topic belongs to the material's course.",
    responses={
        400: {"description": "The topic ID is empty"},
        401: {"description": "Lecturer authentication is required"},
        403: {"description": "The lecturer is not authorized for this course"},
        404: {"description": "The material or topic was not found"},
        502: {"description": "Supabase could not update the material"},
        503: {"description": "Supabase or lecturer authorization is not configured"},
    },
)
def assign_material_topic(
    material_id: str,
    assignment: TopicAssignment,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    """Assign an existing course topic to the specified learning material."""
    topic_id = assignment.topic_id.strip()
    if not topic_id:
        raise HTTPException(status_code=400, detail=EMPTY_TOPIC_ID_DETAIL)

    try:
        return courses_service.assign_material_topic(material_id, topic_id, lecturer)
    except authorization_service.LecturerNotAuthorized as exc:
        raise HTTPException(status_code=403, detail="Lecturer is not authorized for this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course authorization is not configured") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=EMPTY_TOPIC_ID_DETAIL) from exc
    except courses_service.TopicNotFound as exc:
        raise HTTPException(status_code=404, detail=TOPIC_NOT_FOUND_DETAIL) from exc
    except courses_service.MaterialNotFound as exc:
        raise HTTPException(status_code=404, detail=MATERIAL_NOT_FOUND_DETAIL) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to assign topic to material",
        ) from exc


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


@router.post(
    "/{course_id}/quizzes",
    response_model=QuizResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a multiple-choice quiz",
    responses={
        400: {"description": "The course ID is blank"},
        401: {"description": "Lecturer authentication is required"},
        403: {"description": "The lecturer is not authorized for this course"},
        422: {"description": "The quiz or one of its questions/options is invalid"},
        502: {"description": "Supabase could not create the quiz"},
        503: {"description": "Supabase or lecturer authorization is not configured"},
    },
)
def create_quiz(
    course_id: str,
    quiz: QuizCreateRequest,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    if not course_id.strip():
        raise HTTPException(status_code=400, detail="Course ID is required")
    return _create_quiz(course_id, quiz, lecturer)


@router.get(
    "/{course_id}/quizzes",
    response_model=list[QuizSummaryResponse],
    summary="List quizzes in a course",
    responses={
        401: {"description": "Lecturer authentication is required"},
        403: {"description": "The lecturer is not authorized for this course"},
        502: {"description": "Supabase could not return the quizzes"},
        503: {"description": "Supabase or lecturer authorization is not configured"},
    },
)
def list_quizzes(
    course_id: str,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    if not course_id.strip():
        raise HTTPException(status_code=400, detail="Course ID is required")
    return _read_quiz(courses_service.list_quizzes, course_id, lecturer)


@router.get(
    "/{course_id}/quizzes/{quiz_id}",
    response_model=QuizResponse,
    summary="Read a quiz for lecturer reopening",
    responses={
        401: {"description": "Lecturer authentication is required"},
        403: {"description": "The lecturer is not authorized for this course"},
        404: {"description": "The quiz was not found in this course"},
        502: {"description": "Supabase could not return the quiz"},
        503: {"description": "Supabase or lecturer authorization is not configured"},
    },
)
def get_quiz(
    course_id: str,
    quiz_id: str,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    if not course_id.strip():
        raise HTTPException(status_code=400, detail="Course ID is required")
    if not quiz_id.strip():
        raise HTTPException(status_code=400, detail="Quiz ID is required")
    return _read_quiz(courses_service.get_quiz, course_id, quiz_id, lecturer)


@router.post(
    "/{course_id}/assignments/{assignment_id}/submissions",
    response_model=SubmissionReceipt,
    status_code=status.HTTP_201_CREATED,
    summary="Submit an assignment",
)
async def submit_assignment(
    course_id: str,
    assignment_id: str,
    student: authorization_service.StudentPrincipal = Depends(get_current_student),
    file: UploadFile = File(...),
):
    if not course_id.strip() or not assignment_id.strip():
        raise HTTPException(status_code=400, detail="Course and assignment IDs are required")
    file_name, content_type, content = await _read_validated_upload(file, MAX_SUBMISSION_SIZE, "5 MiB")

    try:
        # The service waits for Supabase, so it runs in a thread and other requests are not blocked.
        return await run_in_threadpool(
            courses_service.submit_assignment,
            course_id=course_id,
            assignment_id=assignment_id,
            student=student,
            file_name=file_name,
            content_type=content_type,
            content=content,
        )
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Course enrollment verification is not configured",
        ) from exc
    except courses_service.StudentNotEnrolled as exc:
        raise HTTPException(status_code=403, detail="Student is not enrolled in this course") from exc
    except courses_service.AssignmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Assignment not found in this course") from exc
    except courses_service.AssignmentSubmissionAlreadyExists as exc:
        raise HTTPException(
            status_code=409,
            detail="You have already submitted this assignment",
        ) from exc
    except courses_service.AssignmentDeadlinePassed as exc:
        raise HTTPException(status_code=410, detail="The assignment due date has passed") from exc
    except courses_service.InvalidSubmissionPath as exc:
        raise HTTPException(status_code=400, detail="Course or assignment ID is not a valid path segment") from exc
    except SupabaseDependencyUnavailable as exc:
        raise HTTPException(status_code=503, detail="Assignment service is not available") from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Submission storage or database is not configured") from exc
    except SupabaseResponseError as exc:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid response") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Failed to store the assignment submission") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get(
    "/{course_id}/assignments/{assignment_id}/submissions/me",
    response_model=SubmissionReceipt,
    summary="Get my assignment submission receipt",
)
def get_my_assignment_submission(
    course_id: str,
    assignment_id: str,
    student: authorization_service.StudentPrincipal = Depends(get_current_student),
):
    try:
        return courses_service.get_my_submission(course_id, assignment_id, student)
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Course enrollment verification is not configured",
        ) from exc
    except courses_service.StudentNotEnrolled as exc:
        raise HTTPException(status_code=403, detail="Student is not enrolled in this course") from exc
    except courses_service.AssignmentNotFound as exc:
        raise HTTPException(status_code=404, detail="Assignment not found in this course") from exc
    except courses_service.SubmissionNotFound as exc:
        raise HTTPException(status_code=404, detail="Submission not found") from exc
    except SupabaseDependencyUnavailable as exc:
        raise HTTPException(status_code=503, detail="Assignment service is not available") from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Submission database is not configured") from exc
    except SupabaseResponseError as exc:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid response") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Failed to fetch the assignment submission") from exc


@router.get(
    "/{course_id}/assignments",
    response_model=list[AssignmentResponse],
    summary="List course assignments",
    description="List the assignments of a course for its members, ordered by due date.",
    responses={
        401: {"description": "Authentication is required"},
        403: {"description": "The user is not a member of this course"},
        502: {"description": "Supabase could not return the assignments"},
        503: {"description": "Supabase is not configured"},
    },
)
def list_assignments(
    course_id: str,
    user: authorization_service.UserPrincipal = Depends(get_current_user),
):
    """Return the assignments of the specified course."""
    try:
        return courses_service.list_assignments(course_id, user)
    except courses_service.NotCourseMember as exc:
        raise HTTPException(status_code=403, detail="User is not a member of this course") from exc
    except authorization_service.EnrollmentAuthorizationUnavailable as exc:
        raise HTTPException(status_code=503, detail="Course authorization is not configured") from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (SupabaseResponseError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=502, detail="Failed to fetch assignments from Supabase") from exc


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
    "/submissions/{submission_id}/download",
    response_model=SubmissionDownloadResponse,
)
def download_submission(
    submission_id: str,
    reader: authorization_service.LecturerPrincipal | authorization_service.StudentPrincipal = Depends(
        get_current_submission_reader
    ),
):
    return _download_submission(submission_id, reader)


@router.get(
    "/{course_id}/assignments/{assignment_id}",
    response_model=AssignmentResponse,
)
def get_assignment(
    course_id: str,
    assignment_id: str,
    user: authorization_service.UserPrincipal = Depends(get_current_user),
):
    return _read_assignment(courses_service.get_assignment, course_id, assignment_id, user)


@router.get(
    "/{course_id}/assignments/{assignment_id}/guidelines/download",
    response_model=AssignmentGuidelinesDownloadResponse,
)
def download_assignment_guidelines(
    course_id: str,
    assignment_id: str,
    user: authorization_service.UserPrincipal = Depends(get_current_user),
):
    return _read_assignment(
        courses_service.create_assignment_guidelines_download,
        course_id,
        assignment_id,
        user,
    )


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
