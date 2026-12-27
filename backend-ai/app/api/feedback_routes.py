"""HTTP layer of the feedback review (task 157). Mounted at /api/ai."""
from typing import Literal
from uuid import UUID

import asyncio

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.student_content import require_token
from app.data import supabase_client
from app.data.supabase_client import SupabaseNotConfigured
from app.services import feedback_service as service

router = APIRouter(prefix="/feedback", tags=["feedback"])

MAX_ID = 2**63 - 1


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DraftRequest(_Body):
    student_id: UUID
    course_id: str = Field(min_length=1, max_length=100)
    assignment_id: str = Field(min_length=1, max_length=100)
    submission_id: str = Field(min_length=1, max_length=100)
    feedback_text: str = Field(min_length=1, max_length=5000)
    score: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)


class EditRequest(_Body):
    feedback_text: str | None = Field(default=None, min_length=1, max_length=5000)
    score: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)

    @model_validator(mode="after")
    def something_to_change(self):
        sent = self.model_dump(exclude_unset=True)
        if not sent or None in sent.values():
            raise ValueError("send feedback_text and/or score, without null")
        return self


def current_token(token: str = Depends(require_token)) -> str:
    try:
        if asyncio.run(supabase_client.verified_user_id(token)) is None:
            raise HTTPException(status_code=401, detail="Authentication required",
                                headers={"WWW-Authenticate": "Bearer"})
    except SupabaseNotConfigured:
        raise HTTPException(status_code=503, detail="Database is not configured")
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(status_code=502, detail="Authentication service unavailable")
    return token


def _run(action, *args):
    """Call the service and translate its errors to HTTP errors."""
    try:
        return action(*args)
    except service.NotTeachingStaff:
        raise HTTPException(status_code=403, detail="Only teaching staff may do this")
    except service.FeedbackNotFound:
        raise HTTPException(status_code=404, detail="Feedback not found")
    except service.AlreadyApproved:
        raise HTTPException(status_code=409, detail="Approved feedback cannot be changed")
    except service.MissingScore:
        raise HTTPException(status_code=400, detail="A score is required before approval")
    except SupabaseNotConfigured:
        raise HTTPException(status_code=503, detail="Database is not configured")
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 409:
            raise HTTPException(status_code=409, detail="Submission already has feedback, or unknown student")
        if error.response.status_code == 403:
            raise HTTPException(status_code=403,
                                detail="Not allowed. Check that the student is enrolled in this course")
        raise HTTPException(status_code=502, detail="Database request failed, nothing was saved")
    except (service.SaveFailed, httpx.HTTPError):
        raise HTTPException(status_code=502, detail="Database request failed, nothing was saved")


@router.get("")
def list_feedback(
    status: Literal["pending", "approved", "rejected"] | None = None,
    submission_id: str | None = Query(default=None, min_length=1, max_length=100),
    token: str = Depends(current_token),
):
    return _run(service.list_feedback, token, status, submission_id)


@router.get("/assignments/{assignment_id}/students/{student_id}/bundle")
def get_submission_feedback_bundle(
    assignment_id: str = Path(min_length=1, max_length=100),
    student_id: UUID = Path(...),
    submission_id: str | None = Query(default=None, min_length=1, max_length=100),
    token: str = Depends(current_token),
):
    return _run(
        service.get_submission_feedback_bundle,
        token,
        assignment_id,
        str(student_id),
        submission_id,
    )


@router.get("/{feedback_id}")
def get_feedback(feedback_id: int = Path(ge=1, le=MAX_ID), token: str = Depends(current_token)):
    return _run(service.get_feedback, token, feedback_id)


@router.post("", status_code=201)
def create_draft(body: DraftRequest, token: str = Depends(current_token)):
    return _run(service.create_draft, token, body.model_dump(mode="json"))


@router.patch("/{feedback_id}")
def edit_feedback(body: EditRequest, feedback_id: int = Path(ge=1, le=MAX_ID),
                  token: str = Depends(current_token)):
    return _run(service.edit, token, feedback_id, body.model_dump(exclude_unset=True))


@router.post("/{feedback_id}/approve")
def approve_feedback(feedback_id: int = Path(ge=1, le=MAX_ID), token: str = Depends(current_token)):
    return _run(service.approve, token, feedback_id)


@router.post("/{feedback_id}/reject")
def reject_feedback(feedback_id: int = Path(ge=1, le=MAX_ID), token: str = Depends(current_token)):
    return _run(service.reject, token, feedback_id)