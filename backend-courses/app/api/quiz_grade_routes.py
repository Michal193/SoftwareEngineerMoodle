"""Quiz grades: the staff publishes the results and a student sees her own grade (AB#274, US 68)."""
from datetime import datetime
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.routes import get_current_lecturer, get_current_student
from app.data.supabase_client import SupabaseNotConfigured, SupabaseResponseError
from app.services import authorization_service, courses_service, quiz_grade_service

router = APIRouter(tags=["quizzes"])

NOT_PUBLISHED = "התוצאות טרם פורסמו"


class QuizResultsResponse(BaseModel):
    id: str
    results_published: bool
    results_published_at: datetime


class HiddenGradeResponse(BaseModel):
    """Before the results are published there is no score field at all."""
    results_published: Literal[False]
    message: str


class QuizGradeResponse(BaseModel):
    results_published: Literal[True]
    score: float
    max_score: float
    submitted_at: datetime


def _answer(action, *args):
    try:
        return action(*args)
    except authorization_service.LecturerNotAuthorized:
        raise HTTPException(403, "Lecturer is not authorized for this course") from None
    except courses_service.StudentNotEnrolled:
        raise HTTPException(403, "Student is not enrolled in this course") from None
    except courses_service.QuizNotFound:
        raise HTTPException(404, "Quiz not found") from None
    except quiz_grade_service.QuizNotSubmitted:
        raise HTTPException(404, "No submitted quiz") from None
    except quiz_grade_service.QuizStillOpen:
        raise HTTPException(409, "Quiz has not closed yet") from None
    except authorization_service.EnrollmentAuthorizationUnavailable:
        raise HTTPException(503, "Course access verification is not available") from None
    except SupabaseNotConfigured:
        raise HTTPException(503, "Supabase is not configured") from None
    except (SupabaseResponseError, httpx.HTTPError):
        raise HTTPException(502, "Supabase request failed") from None


@router.patch("/{course_id}/quizzes/{quiz_id}/results/publish", response_model=QuizResultsResponse)
def publish_results(
    course_id: str,
    quiz_id: str,
    lecturer: authorization_service.LecturerPrincipal = Depends(get_current_lecturer),
):
    return _answer(quiz_grade_service.publish_results, course_id, quiz_id, lecturer)


@router.get("/{course_id}/quizzes/{quiz_id}/grade", response_model=QuizGradeResponse | HiddenGradeResponse)
def get_my_grade(
    course_id: str,
    quiz_id: str,
    student: authorization_service.StudentPrincipal = Depends(get_current_student),
):
    grade = _answer(quiz_grade_service.get_my_grade, course_id, quiz_id, student)
    return grade if grade["results_published"] else {**grade, "message": NOT_PUBLISHED}
