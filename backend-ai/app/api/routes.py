
from fastapi import APIRouter, Header, HTTPException, Path
from pydantic import BaseModel
from app.data import submission_repository
from app.data.supabase_client import SupabaseNotConfigured
from app.services import ai_service, submission_service
from app.services.ai_service import DetailLevel
import httpx

router = APIRouter()


@router.get("/ping")
def ping():
    return ai_service.ping()


class SummaryRequest(BaseModel):
    text: str
    detail_level: DetailLevel = "detailed"


@router.post("/summary")
async def create_summary(request: SummaryRequest):
    if not request.text.strip():
        raise HTTPException(
            status_code=400,
            detail="Text cannot be empty"
        )

    try:
        summary = await ai_service.generate_summary(request.text, request.detail_level)
        return {"summary": summary}

    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="AI service timeout"
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Failed to generate summary"
        )


@router.post("/submissions/{submission_id}/prepare")
def prepare_submission(
    submission_id: str = Path(pattern=r"^[A-Za-z0-9-]{1,64}$"),
    authorization: str = Header(default=""),
):
    """Task 141: get the submitted file and prepare it for analysis.

    The text itself is not returned: it stays on the server.
    """
    scheme, _, token = authorization.partition(" ")
    token = token.strip() if scheme.lower() == "bearer" else ""

    try:
        prepared = submission_service.prepare_submission(submission_id, token)
    except submission_service.NotAuthenticated:
        raise HTTPException(status_code=401, detail="Authentication required")
    except (submission_service.NotAllowed, submission_repository.SubmissionForbidden):
        raise HTTPException(status_code=403, detail="Not allowed to review this submission")
    except submission_repository.SubmissionNotFound:
        raise HTTPException(status_code=404, detail="Submission not found")
    except submission_service.FileTooLarge:
        raise HTTPException(status_code=413, detail="File is too large to analyze")
    except submission_service.UnsupportedFile:
        raise HTTPException(status_code=415, detail="Unsupported file type. Use txt, docx or pdf")
    except submission_service.UnreadableFile:
        raise HTTPException(status_code=422, detail="The file is empty or cannot be read")
    except SupabaseNotConfigured:
        raise HTTPException(status_code=503, detail="Database is not configured")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Failed to retrieve the submission")

    return {
        "submissionId": submission_id,
        "fileName": prepared["file_name"],
        "characters": len(prepared["text"]),
        "status": "ready",
    }
