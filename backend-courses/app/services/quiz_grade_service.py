"""Business logic for quiz grades (AB#274, US 68)."""
from app.data import quiz_grade_repository
from app.data.quiz_publish_repository import QuizRequestRefused
from app.data.supabase_client import SupabaseResponseError
from app.services import authorization_service, courses_service


class QuizNotSubmitted(Exception):
    pass


class QuizStillOpen(Exception):
    pass


# What each message of the database functions means.
_REFUSALS = {
    "Only course staff can publish results": authorization_service.LecturerNotAuthorized,
    "Quiz not found": courses_service.QuizNotFound,
    "Quiz has not closed yet": QuizStillOpen,
    "No submitted quiz": QuizNotSubmitted,
}


def _run(action, *args) -> dict:
    try:
        return action(*args)
    except QuizRequestRefused as refusal:
        meaning = _REFUSALS.get(str(refusal))
        if meaning is None:
            raise SupabaseResponseError("Supabase refused the quiz request") from refusal
        raise meaning from refusal


def publish_results(course_id: str, quiz_id: str, lecturer: authorization_service.LecturerPrincipal) -> dict:
    if authorization_service.verify_lecturer_course_access(
        lecturer.lecturer_id, course_id, lecturer.access_token
    ) is not True:
        raise authorization_service.LecturerNotAuthorized
    return _run(quiz_grade_repository.publish_results, course_id, quiz_id, lecturer.access_token)


def get_my_grade(course_id: str, quiz_id: str, student: authorization_service.StudentPrincipal) -> dict:
    """The grade of the signed-in student, or only {"results_published": False} before publishing."""
    if authorization_service.verify_student_enrollment(student, course_id) is not True:
        raise courses_service.StudentNotEnrolled
    grade = _run(quiz_grade_repository.get_my_grade, course_id, quiz_id, student.access_token)
    # A second guard: nothing about the grade passes before the results are published.
    return grade if grade.get("results_published") is True else {"results_published": False}
