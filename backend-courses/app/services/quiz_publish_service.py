"""Business logic for publishing quizzes (AB#270, US 66)."""
from datetime import datetime

from app.data import quiz_publish_repository
from app.data.quiz_publish_repository import QuizRequestRefused
from app.services import authorization_service, courses_service


class QuizNotFound(Exception):
    pass


class InvalidQuizPublication(Exception):
    """The dates or the questions do not allow publishing. The text is shown to the lecturer."""


class QuizNotPublished(Exception):
    pass


class QuizNotOpen(Exception):
    pass


WINDOW_ORDER = "מועד הסגירה חייב להיות אחרי מועד הפתיחה."
WINDOW_PASSED = "מועד הסגירה כבר עבר."
INVALID_QUESTIONS = "לא ניתן לפרסם בוחן ללא שאלות תקינות."

# What each message of the database functions means. The database checks everything again,
# with its own clock and in the same transaction as the save.
_REFUSALS = {
    "Only course staff can publish a quiz": authorization_service.LecturerNotAuthorized,
    "Quiz not found": QuizNotFound,
    "Quiz must close after it opens": lambda: InvalidQuizPublication(WINDOW_ORDER),
    "Quiz closing time has passed": lambda: InvalidQuizPublication(WINDOW_PASSED),
    "Quiz has no valid questions": lambda: InvalidQuizPublication(INVALID_QUESTIONS),
    "Student is not enrolled in this course": courses_service.StudentNotEnrolled,
    "Quiz is not published": QuizNotPublished,
    "Quiz is not open now": QuizNotOpen,
}


def _translate(refusal: QuizRequestRefused) -> Exception:
    meaning = _REFUSALS.get(str(refusal))
    if meaning is None:
        return quiz_publish_repository.SupabaseResponseError("Supabase refused the quiz request")
    return meaning()


def publish_quiz(
    course_id: str,
    quiz_id: str,
    opens_at: datetime,
    closes_at: datetime,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    if authorization_service.verify_lecturer_course_access(
        lecturer.lecturer_id, course_id, lecturer.access_token
    ) is not True:
        raise authorization_service.LecturerNotAuthorized
    if closes_at <= opens_at:
        raise InvalidQuizPublication(WINDOW_ORDER)
    try:
        return quiz_publish_repository.publish_quiz(
            course_id, quiz_id, opens_at, closes_at, lecturer.access_token
        )
    except QuizRequestRefused as refusal:
        raise _translate(refusal) from refusal


def list_published_quizzes(course_id: str, user: authorization_service.UserPrincipal) -> list[dict]:
    if authorization_service.verify_course_membership(user, course_id) is not True:
        raise courses_service.NotCourseMember
    try:
        return quiz_publish_repository.list_published_quizzes(course_id, user.access_token)
    except QuizRequestRefused as refusal:
        raise _translate(refusal) from refusal


def require_open_quiz(
    course_id: str, quiz_id: str, student: authorization_service.StudentPrincipal
) -> dict:
    """Shared with quiz-taking (AB#272): returns the quiz only while the student may answer it.

    Raises StudentNotEnrolled (403), QuizNotPublished (403) or QuizNotOpen (409).
    """
    if authorization_service.verify_student_enrollment(student, course_id) is not True:
        raise courses_service.StudentNotEnrolled
    try:
        return quiz_publish_repository.require_open_quiz(course_id, quiz_id, student.access_token)
    except QuizRequestRefused as refusal:
        raise _translate(refusal) from refusal
