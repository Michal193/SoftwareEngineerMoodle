from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.data import saved_summaries as storage
from app.data.supabase_client import SupabaseNotConfigured
from app.services.ai_service import DetailLevel

router = APIRouter(prefix="/summaries")
bearer = HTTPBearer(auto_error=False)
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
SummaryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50000)]
STORAGE_ERRORS = (SupabaseNotConfigured, httpx.HTTPError, ValueError, KeyError, IndexError, TypeError)


class SaveSummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: Identifier
    material_id: Identifier
    summary: SummaryText
    detail_level: DetailLevel


class SavedSummary(SaveSummaryRequest):
    model_config = ConfigDict(extra="ignore")

    id: UUID
    course_name: str
    material_name: str
    created_at: datetime


@dataclass(frozen=True)
class StudentSession:
    user_id: UUID
    token: str


@dataclass(frozen=True)
class CourseMaterial:
    course_name: str
    material_name: str


def require_session(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> StudentSession:
    if credentials is not None:
        try:
            user_id = storage.verified_user_id(credentials.credentials)
        except STORAGE_ERRORS:
            raise HTTPException(503, "Authentication unavailable") from None
        if user_id is not None:
            return StudentSession(user_id, credentials.credentials)
    raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})


Session = Annotated[StudentSession, Depends(require_session)]


def require_course_material(request: SaveSummaryRequest, session: Session) -> CourseMaterial:
    """Resolve canonical names and verify course access using the team's course contract."""
    # The enrollment and canonical course/material lookup contract is pending.
    raise HTTPException(503, "Course material authorization unavailable")


@router.post("", status_code=201)
def save_summary(
    request: SaveSummaryRequest,
    session: Session,
    material: Annotated[CourseMaterial, Depends(require_course_material)],
) -> SavedSummary:
    row = {
        **request.model_dump(),
        "user_id": str(session.user_id),
        "course_name": material.course_name,
        "material_name": material.material_name,
    }
    try:
        return SavedSummary.model_validate(storage.insert_summary(row))
    except STORAGE_ERRORS:
        raise HTTPException(503, "Summary storage unavailable") from None


@router.get("")
def list_summaries(
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[SavedSummary]:
    try:
        rows = storage.read_summaries(
            session.token, session.user_id, order="created_at.desc,id.desc", limit=limit, offset=offset
        )
        return [SavedSummary.model_validate(row) for row in rows]
    except STORAGE_ERRORS:
        raise HTTPException(503, "Summary storage unavailable") from None


@router.get("/{summary_id}")
def get_summary(summary_id: UUID, session: Session) -> SavedSummary:
    try:
        rows = storage.read_summaries(session.token, session.user_id, id=f"eq.{summary_id}", limit=1)
        if rows:
            return SavedSummary.model_validate(rows[0])
    except STORAGE_ERRORS:
        raise HTTPException(503, "Summary storage unavailable") from None
    raise HTTPException(404, "Summary not found")
