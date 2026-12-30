"""Tasks 141 and 286: prepare a submitted file, and run its AI review."""
import httpx
from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field

from app.api.student_content import Token
from app.data import submission_repository as repository
from app.data.supabase_client import SupabaseNotConfigured
from app.services import review_service
from app.services import submission_service as service

router = APIRouter()

ERRORS = [
    ((service.NotAuthenticated, repository.SubmissionNotAuthenticated), 401, "Authentication required"),
    ((service.NotAllowed, repository.SubmissionForbidden), 403, "Not allowed to review this submission"),
    ((repository.SubmissionNotFound,), 404, "Submission not found"),
    ((repository.SubmissionFileMissing,), 404, "The submission has no file"),
    ((service.FileTooLarge, repository.SubmissionFileTooLarge), 413, "File is too large to analyze"),
    ((service.UnsupportedFile,), 415, "Unsupported file type. Use txt, docx or pdf"),
    ((service.UnreadableFile,), 422, "The file is empty or cannot be read"),
    ((review_service.DraftExists,), 409, "This submission already has a feedback draft"),
    ((review_service.AiNotConfigured,), 503, "AI service is not configured"),
    ((review_service.AiTimeout,), 504, "AI service timeout"),
    ((review_service.AiFailed,), 502, "AI analysis failed"),
    ((SupabaseNotConfigured,), 503, "Database is not configured"),
    ((repository.CoursesUnavailable,), 503, "Course access verification is unavailable"),
    ((repository.InvalidCoursesResponse, httpx.HTTPError, ValueError), 502, "Failed to retrieve the submission"),
]


def _http_error(error: Exception) -> HTTPException | None:
    for types, status, detail in ERRORS:
        if isinstance(error, types):
            headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
            return HTTPException(status, detail, headers=headers)
    return None


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    assignment_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")


@router.post("/submissions/{submission_id}/analyze", status_code=201)
def analyze_submission(
    body: AnalyzeRequest,
    token: Token,
    submission_id: str = Path(pattern=r"^[A-Za-z0-9-]{1,64}$"),
):
    """Run the AI review and save it as a draft that waits for staff approval."""
    try:
        draft = review_service.analyze_submission(submission_id, body.course_id, body.assignment_id, token)
    except Exception as error:
        http_error = _http_error(error)
        if http_error:
            raise http_error from None
        raise

    return {
        "submissionId": submission_id,
        "feedbackId": draft["id"],
        "status": draft["status"],
        "feedbackText": draft["feedback_text"],
        "suggestedScore": draft["score"],
    }


@router.post("/submissions/{submission_id}/prepare")
def prepare_submission(
    token: Token,
    submission_id: str = Path(pattern=r"^[A-Za-z0-9-]{1,64}$"),
):
    """The text itself is not returned: it stays on the server."""
    try:
        prepared = service.prepare_submission(submission_id, token)
    except Exception as error:
        http_error = _http_error(error)
        if http_error:
            raise http_error from None
        raise

    return {
        "submissionId": submission_id,
        "fileName": prepared["file_name"],
        "characters": len(prepared["text"]),
        "status": "ready",
    }
