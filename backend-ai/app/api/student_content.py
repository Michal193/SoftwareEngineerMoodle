from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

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


class SaveSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    course_id: str = Field(min_length=1, max_length=100)
    material_id: str = Field(min_length=1, max_length=100)
    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50000)]
    detail_level: DetailLevel


class PublishedSuggestion(BaseModel):
    id: int
    assignment_id: str
    submission_id: str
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


@router.post("/summaries/{source}", status_code=201)
def save_summary(source: Literal["demo", "course"], body: SaveSummary, response: Response, token: Token):
    try:
        saved_id = supabase_client.save_summary(source, token, {
            "p_id": str(body.id),
            "p_course_id": body.course_id,
            "p_material_id": body.material_id,
            "p_summary": body.summary,
            "p_detail_level": body.detail_level,
        })
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        if status == 401:
            raise HTTPException(
                401, "Authentication required", headers={"WWW-Authenticate": "Bearer"},
            ) from None
        if status in (400, 403, 409):
            raise HTTPException(status, "Summary could not be saved") from None
        raise HTTPException(503, "Summary storage unavailable") from None
    except (supabase_client.SupabaseNotConfigured, httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(503, "Summary storage unavailable") from None
    if saved_id != body.id:
        raise HTTPException(503, "Summary storage unavailable")
    response.headers["Cache-Control"] = "private, no-store"
    return {"id": saved_id}


@router.get("/suggestions", response_model=list[PublishedSuggestion])
def list_suggestions(
    response: Response,
    token: Token,
    assignment_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    submission_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
):
    response.headers["Cache-Control"] = "private, no-store"
    params = {
        "select": "id,assignment_id,submission_id,section,suggestion_text",
        "is_published": "eq.true",
        "order": "assignment_id.asc,submission_id.asc,id.asc",
        "offset": offset,
        "limit": limit,
    }
    if assignment_id is not None:
        params["assignment_id"] = f"eq.{assignment_id}"
    if submission_id is not None:
        params["submission_id"] = f"eq.{submission_id}"
    return read_student_rows("improvement_suggestions", token, params)
