
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from app.data import auth_client
from app.data.supabase_client import SupabaseNotConfigured
from app.services import ai_service, review_service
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


class StudentAnswer(BaseModel):
    question_id: str = Field(min_length=1, max_length=100)
    answer: str = Field(default="", max_length=2000)


class ReviewRequest(BaseModel):
    practice_id: str = Field(min_length=1, max_length=100)
    answers: list[StudentAnswer] = Field(min_length=1, max_length=50)


@router.post("/practice/review")
async def review_practice(request: ReviewRequest, authorization: str = Header(default="")):
    """Task 197: find the wrong answers and explain each one with AI.

    Response: {"wrongAnswers": [{questionId, questionText, studentAnswer,
    correctAnswer, explanation}]}. explanation is null when the AI is not
    available: the results are still returned.
    """
    answers = [item.model_dump() for item in request.answers]
    scheme, _, token = authorization.partition(" ")

    try:
        # Only a logged-in user may get a review: it contains the correct answers.
        user = (
            auth_client.get_user(token.strip())
            if scheme.lower() == "bearer" and token.strip()
            else None
        )
        if not user or not user.get("id"):
            raise HTTPException(status_code=401, detail="Authentication required")

        # Logged in is not enough: the user must be allowed to open THIS practice,
        # otherwise anyone could read the correct answers of any practice.
        return await review_service.review_practice(str(user["id"]), request.practice_id, answers)

    except review_service.PracticeNotFound:
        raise HTTPException(status_code=404, detail="Practice not found")

    except review_service.PracticeAccessDenied:
        raise HTTPException(status_code=403, detail="Access to this practice is not allowed")

    except review_service.InvalidAnswers as error:
        raise HTTPException(status_code=400, detail=str(error))

    except SupabaseNotConfigured:
        raise HTTPException(status_code=503, detail="Database is not configured")

    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Failed to load the answer key")
