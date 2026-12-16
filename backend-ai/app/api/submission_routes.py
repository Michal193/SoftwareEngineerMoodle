"""Task 141: get a submitted file and prepare it for analysis."""
import httpx
from fastapi import APIRouter, HTTPException, Path

from app.api.student_content import Token
from app.data import submission_repository as repository
from app.data.supabase_client import SupabaseNotConfigured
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
    ((SupabaseNotConfigured,), 503, "Database is not configured"),
    ((repository.CoursesUnavailable,), 503, "Course access verification is unavailable"),
    ((repository.InvalidCoursesResponse, httpx.HTTPError, ValueError), 502, "Failed to retrieve the submission"),
]


@router.post("/submissions/{submission_id}/prepare")
def prepare_submission(
    token: Token,
    submission_id: str = Path(pattern=r"^[A-Za-z0-9-]{1,64}$"),
):
    """The text itself is not returned: it stays on the server."""
    try:
        prepared = service.prepare_submission(submission_id, token)
    except Exception as error:
        for types, status, detail in ERRORS:
            if isinstance(error, types):
                headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
                raise HTTPException(status, detail, headers=headers) from None
        raise

    return {
        "submissionId": submission_id,
        "fileName": prepared["file_name"],
        "characters": len(prepared["text"]),
        "status": "ready",
    }
