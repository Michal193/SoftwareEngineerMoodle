from datetime import datetime
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.data import supabase_client
from app.services.ai_service import DetailLevel

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


class SummaryMetadata(BaseModel):
    id: UUID
    course_name: str
    material_name: str
    detail_level: DetailLevel
    created_at: datetime


class SavedSummary(SummaryMetadata):
    summary: str


class PublishedSuggestion(BaseModel):
    id: int
    section: str | None
    suggestion_text: str


def require_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is None or not credentials.credentials.strip():
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


Token = Annotated[str, Depends(require_token)]
SUMMARY_METADATA = "id,course_name,material_name,detail_level,created_at"


def read_student_rows(table: str, token: str, params: dict) -> list:
    try:
        return supabase_client.select_as_user(table, token, params)
    except httpx.HTTPStatusError as error:
        if error.response.status_code in (401, 403):
            raise HTTPException(
                401, "Authentication required", headers={"WWW-Authenticate": "Bearer"}
            ) from None
        raise HTTPException(503, "Student content unavailable") from None
    except (supabase_client.SupabaseNotConfigured, httpx.HTTPError, ValueError):
        raise HTTPException(503, "Student content unavailable") from None


@router.get("/summaries", response_model=list[SummaryMetadata])
def list_summaries(
    response: Response,
    token: Token,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    response.headers["Cache-Control"] = "private, no-store"
    return read_student_rows("saved_summaries", token, {
        "select": SUMMARY_METADATA,
        "order": "created_at.desc,id.desc",
        "limit": limit,
        "offset": offset,
    })


@router.get("/summaries/{summary_id}", response_model=SavedSummary)
def get_summary(summary_id: UUID, response: Response, token: Token):
    response.headers["Cache-Control"] = "private, no-store"
    rows = read_student_rows("saved_summaries", token, {
        "select": f"{SUMMARY_METADATA},summary",
        "id": f"eq.{summary_id}",
        "limit": 1,
    })
    if not rows:
        raise HTTPException(404, "Summary not found")
    return rows[0]


@router.get("/suggestions", response_model=list[PublishedSuggestion])
def list_suggestions(
    response: Response,
    token: Token,
    assignment_id: Annotated[str, Query(min_length=1, max_length=100)],
    submission_id: Annotated[str, Query(min_length=1, max_length=100)],
):
    response.headers["Cache-Control"] = "private, no-store"
    return read_student_rows("improvement_suggestions", token, {
        "select": "id,section,suggestion_text",
        "assignment_id": f"eq.{assignment_id}",
        "submission_id": f"eq.{submission_id}",
        "is_published": "eq.true",
        "order": "id.asc",
    })
