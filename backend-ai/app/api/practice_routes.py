import asyncio
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.student_content import Token
from app.data import practice_repository, supabase_client
from app.services import explanation_service
from app.services import practice_service as service
from app.services.practice_catalog import DEMO_COURSES
from app.services import practice_materials

router = APIRouter(prefix="/practice", tags=["practice"])
rate_limiter = service.PracticeRateLimiter()


async def require_principal(token: Token) -> UUID:
    try:
        owner = await supabase_client.verified_user_id(token)
    except (supabase_client.SupabaseNotConfigured, httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(503, "Authentication unavailable") from None
    if owner is None:
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    return owner


Principal = Annotated[UUID, Depends(require_principal)]
NonEmptyId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class StartPractice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: NonEmptyId
    topic_id: NonEmptyId | None = None
    mode: Literal["practice", "exam"]
    source: Literal["demo", "course"] = "demo"
    detail_level: Literal["basic", "standard", "detailed"] = "standard"


class SubmitPractice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: list[service.Option | None] = Field(min_length=5, max_length=10)


@router.get("/catalog")
async def catalog(owner: Principal):
    return [
        {
            "id": course.id,
            "title": course.title,
            "topics": [{"id": topic.id, "title": topic.title} for topic in course.topics],
        }
        for course in DEMO_COURSES.values()
    ]


@router.post("/attempts", status_code=201)
async def start_practice(body: StartPractice, owner: Principal, token: Token, response: Response):
    if body.mode == "exam" and body.topic_id is not None:
        raise HTTPException(422, "A simulation covers the whole course")
    if body.mode == "practice" and body.topic_id is None:
        raise HTTPException(422, "A topic is required for practice")
    demo_source = get_demo_source(body) if body.source == "demo" else None
    try:
        rate_limiter.reserve_request(owner)
        async with asyncio.timeout(29):
            source = demo_source
            if source is None:
                source = await practice_materials.source_text(body.course_id, body.topic_id, token)

            if body.detail_level == "standard":
                questions = await service.generate_questions(source, service.QUESTION_COUNTS[body.mode])
            else:
                questions = await service.generate_questions(
                    source, service.QUESTION_COUNTS[body.mode], detail_level=body.detail_level
                )

        attempt_id = await practice_repository.create_attempt(
            owner, body.course_id, body.topic_id, body.mode, body.source,
            [question.model_dump() for question in questions],
        )
        response.headers["Cache-Control"] = "private, no-store"
        return service.public_attempt(attempt_id, questions)
    except service.TooManyRequests as error:
        raise HTTPException(
            429, "Too many practice requests", headers={"Retry-After": str(error.retry_after)},
        ) from None
    except service.PracticeCapacityReached:
        raise HTTPException(503, "Practice service busy") from None
    except practice_repository.PracticeAccessDenied:
        raise HTTPException(403, "Course practice unavailable") from None
    except practice_repository.PracticeStorageUnavailable:
        raise HTTPException(503, "Practice storage unavailable") from None
    except (TimeoutError, httpx.TimeoutException):
        raise HTTPException(504, "Practice generation timed out") from None
    except practice_materials.NoPracticeMaterial:
        raise HTTPException(422, "No readable material for this selection") from None
    except httpx.HTTPStatusError as error:
        if error.response.status_code in (401, 403, 404):
            raise HTTPException(error.response.status_code, "Course material unavailable") from None
        raise HTTPException(502, "Unable to generate practice questions") from None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, RuntimeError):
        raise HTTPException(502, "Unable to generate practice questions") from None


def get_demo_source(body: StartPractice) -> str:
    course = DEMO_COURSES.get(body.course_id)
    if course is None:
        raise HTTPException(404, "Course not found")
    topics = [topic for topic in course.topics if body.topic_id is None or topic.id == body.topic_id]
    if not topics:
        raise HTTPException(404, "Topic not found in the chosen course")
    return "\n\n".join(f"{topic.title}\n{topic.text}" for topic in topics)


@router.post("/attempts/{attempt_id}/submit")
async def submit_practice(
    attempt_id: UUID, body: SubmitPractice, owner: Principal, response: Response,
):
    try:
        result = await practice_repository.submit_attempt(attempt_id, owner, body.answers)
    except practice_repository.PracticeNotFound:
        raise HTTPException(404, "Practice session not found") from None
    except practice_repository.InvalidAnswers:
        raise HTTPException(422, "Answer count does not match the question count") from None
    except practice_repository.PracticeStorageUnavailable:
        raise HTTPException(503, "Practice storage unavailable") from None
    response.headers["Cache-Control"] = "private, no-store"
    return await explanation_service.add_explanations(result, owner)
