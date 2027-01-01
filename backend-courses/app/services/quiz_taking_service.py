"""Business logic for answering quizzes (AB#272, US 67)."""
from app.data import quiz_taking_repository
from app.data.quiz_publish_repository import QuizRequestRefused
from app.data.supabase_client import SupabaseResponseError
from app.services import authorization_service, courses_service
from app.services.quiz_publish_service import QuizNotOpen, QuizNotPublished


class QuizAlreadySubmitted(Exception):
    pass


class InvalidQuizAnswer(Exception):
    pass


# What each message of the database functions means. The window, the lock and the save are
# checked there in one transaction, so nothing can change between the check and the save.
_REFUSALS = {
    "Student is not enrolled in this course": courses_service.StudentNotEnrolled,
    "Quiz is not published": QuizNotPublished,
    "Quiz is not open now": QuizNotOpen,
    "Quiz was already submitted": QuizAlreadySubmitted,
    "Answer does not belong to this quiz": InvalidQuizAnswer,
}


def _as_student(student: authorization_service.StudentPrincipal, course_id: str, action, *args) -> dict:
    """Runs a database function for an enrolled student. Her ID comes only from her token."""
    if authorization_service.verify_student_enrollment(student, course_id) is not True:
        raise courses_service.StudentNotEnrolled
    try:
        return action(course_id, *args, student.access_token)
    except QuizRequestRefused as refusal:
        meaning = _REFUSALS.get(str(refusal))
        if meaning is None:
            raise SupabaseResponseError("Supabase refused the quiz request") from refusal
        raise meaning from refusal


def take_quiz(course_id: str, quiz_id: str, student: authorization_service.StudentPrincipal) -> dict:
    return _as_student(student, course_id, quiz_taking_repository.take_quiz, quiz_id)


def save_answers(
    course_id: str, quiz_id: str, answers: dict[str, str], student: authorization_service.StudentPrincipal
) -> dict:
    return _as_student(student, course_id, quiz_taking_repository.save_quiz_answers, quiz_id, answers)


def submit_quiz(
    course_id: str, quiz_id: str, answers: dict[str, str], student: authorization_service.StudentPrincipal
) -> dict:
    return _as_student(student, course_id, quiz_taking_repository.submit_quiz, quiz_id, answers)
