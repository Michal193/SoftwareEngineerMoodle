import asyncio

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.api.student_content import Token
from app.data import courses_client
from app.services import ai_service
from app.services.ai_service import DetailLevel

router = APIRouter()


@router.get("/ping")
def ping():
    return ai_service.ping()


class SummaryRequest(BaseModel):
    text: str
    detail_level: DetailLevel = "detailed"


class CourseSummaryRequest(BaseModel):
    course_id: str = Field(min_length=1, max_length=100)
    material_id: str = Field(min_length=1, max_length=100)
    detail_level: DetailLevel = "detailed"


@router.post("/summary")
async def create_summary(request: SummaryRequest):
    if not request.text.strip():
        raise HTTPException(
            status_code=400,
            detail="Text cannot be empty"
        )

    return await summarize(request.text, request.detail_level)


async def summarize(text: str, detail_level: DetailLevel):
    try:
        async with asyncio.timeout(29):
            summary = await ai_service.generate_summary(text, detail_level)
        return {"summary": summary}

    except (TimeoutError, httpx.TimeoutException):
        raise HTTPException(
            status_code=504,
            detail="AI service timeout"
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Failed to generate summary"
        )


@router.post("/summary/course")
async def create_course_summary(request: CourseSummaryRequest, token: Token):
    try:
        async with asyncio.timeout(29):
            data = await courses_client.get(
                courses_client.material_url(request.course_id, request.material_id), token,
            )
            text = data["text"]
            if not isinstance(text, str) or not text.strip() or len(text) > 50000:
                raise ValueError("Invalid learning material")
            return await summarize(text, request.detail_level)
    except (TimeoutError, httpx.TimeoutException):
        raise HTTPException(504, "AI service timeout") from None
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        if status in (401, 403, 404, 413, 415, 422):
            raise HTTPException(status, "Course material cannot be summarized") from None
        raise HTTPException(503, "Course materials unavailable") from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "Course materials unavailable") from None
