import asyncio

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.services import ai_service
from app.services.ai_service import DetailLevel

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
        async with asyncio.timeout(29):
            summary = await ai_service.generate_summary(request.text, request.detail_level)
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
