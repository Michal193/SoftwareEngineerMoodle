"""Answering a quiz: open it, save a draft and submit it once (AB#272, US 67)."""
from datetime import datetime
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.routes import get_current_student
from app.data.supabase_client import SupabaseNotConfigured, SupabaseResponseError
from app.services import authorization_service, courses_service, quiz_publish_service, quiz_taking_service

router = APIRouter(tags=["quizzes"])


class QuizAnswers(BaseModel):
    # {"question id": "id of the chosen option"}. Questions that are not sent keep their saved answer.
    answers: dict[str, str] = Field(max_length=500)


class QuizOptionToTake(BaseModel):
    """No is_correct here: response_model also drops it if it is ever returned by mistake."""
    id: str
    position: int
    option_text: str


class QuizQuestionToTake(BaseModel):
    id: str
    position: int
    question_text: str
    options: list[QuizOptionToTake]


class QuizToTakeResponse(BaseModel):
    id: str
    course_id: str
    title: str
    opens_at: datetime
    closes_at: datetime
    status: Literal["in_progress", "submitted"]
    started_at: datetime
    submitted_at: datetime | None
    answers: dict[str, str]
    questions: list[QuizQuestionToTake]


class SavedAnswersResponse(BaseModel):
    saved_at: datetime
    answered_count: int


class QuizReceiptResponse(BaseModel):
    submission_id: str
    quiz_id: str
    submitted_at: datetime
    answered_count: int
    question_count: int


def _answer(action, *args):
    try:
        return action(*args)
    except courses_service.StudentNotEnrolled:
        raise HTTPException(403, "Student is not enrolled in this course") from None
    except quiz_publish_service.QuizNotPublished:
        raise HTTPException(403, "Quiz is not published") from None
    except quiz_publish_service.QuizNotOpen:
        raise HTTPException(409, "Quiz is not open now") from None
    except quiz_taking_service.QuizAlreadySubmitted:
        raise HTTPException(409, "Quiz was already submitted") from None
    except quiz_taking_service.InvalidQuizAnswer:
        raise HTTPException(422, "Answer does not belong to this quiz") from None
    except authorization_service.EnrollmentAuthorizationUnavailable:
        raise HTTPException(503, "Course access verification is not available") from None
    except SupabaseNotConfigured:
        raise HTTPException(503, "Supabase is not configured") from None
    except (SupabaseResponseError, httpx.HTTPError):
        raise HTTPException(502, "Supabase request failed") from None


@router.get("/{course_id}/quizzes/{quiz_id}/take", response_model=QuizToTakeResponse)
def take_quiz(
    course_id: str,
    quiz_id: str,
    student: authorization_service.StudentPrincipal = Depends(get_current_student),
):
    return _answer(quiz_taking_service.take_quiz, course_id, quiz_id, student)


@router.put("/{course_id}/quizzes/{quiz_id}/answers", response_model=SavedAnswersResponse)
def save_answers(
    course_id: str,
    quiz_id: str,
    body: QuizAnswers,
    student: authorization_service.StudentPrincipal = Depends(get_current_student),
):
    return _answer(quiz_taking_service.save_answers, course_id, quiz_id, body.answers, student)


@router.post("/{course_id}/quizzes/{quiz_id}/submit", response_model=QuizReceiptResponse)
def submit_quiz(
    course_id: str,
    quiz_id: str,
    body: QuizAnswers,
    student: authorization_service.StudentPrincipal = Depends(get_current_student),
):
    return _answer(quiz_taking_service.submit_quiz, course_id, quiz_id, body.answers, student)
