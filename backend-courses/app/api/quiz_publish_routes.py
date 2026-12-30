"""Publishing quizzes and listing the published ones (AB#270, US 66)."""
from datetime import datetime
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel

from app.api.routes import get_current_lecturer, get_current_user
from app.data.supabase_client import SupabaseNotConfigured, SupabaseResponseError
from app.services import authorization_service, courses_service, quiz_publish_service

router = APIRouter(tags=["quizzes"])


class QuizPublishRequest(BaseModel):
    opens_at: AwareDatetime  # a time without a timezone is rejected
    closes_at: AwareDatetime


class QuizPublicationResponse(BaseModel):
    id: str
    course_id: str
    title: str
    is_published: bool
    opens_at: datetime
    closes_at: datetime
    published_at: datetime


class PublishedQuizResponse(BaseModel):
    """What a student may see before the quiz: no questions and no correct answers."""
    id: str
    course_id: str
    title: str
    opens_at: datetime
    closes_at: datetime
    status: Literal["upcoming", "open", "closed"]


def _answer(action, *args):
    try:
        return action(*args)
    except authorization_service.LecturerNotAuthorized:
        raise HTTPException(403, "Lecturer is not authorized for this course") from None
    except courses_service.NotCourseMember:
        raise HTTPException(403, "User is not a member of this course") from None
    except quiz_publish_service.QuizNotFound:
        raise HTTPException(404, "Quiz not found") from None
    except quiz_publish_service.InvalidQuizPublication as error:
        raise HTTPException(422, str(error)) from None
    except authorization_service.EnrollmentAuthorizationUnavailable:
        raise HTTPException(503, "Course access verification is not available") from None
    except SupabaseNotConfigured:
        raise HTTPException(503, "Supabase is not configured") from None
    except (SupabaseResponseError, httpx.HTTPError):
        raise HTTPException(502, "Supabase request failed") from None


@router.patch("/{course_id}/quizzes/{quiz_id}/publish", response_model=QuizPublicationResponse)
def publish_quiz(
    course_id: str,
    quiz_id: str,
    window: QuizPublishRequest,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    return _answer(
        quiz_publish_service.publish_quiz, course_id, quiz_id, window.opens_at, window.closes_at, lecturer
    )


@router.get("/{course_id}/quizzes/published", response_model=list[PublishedQuizResponse])
def list_published_quizzes(
    course_id: str,
    user: authorization_service.UserPrincipal = Depends(get_current_user),
):
    return _answer(quiz_publish_service.list_published_quizzes, course_id, user)
