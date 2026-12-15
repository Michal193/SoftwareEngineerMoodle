"""Business logic for grade notifications (no HTTP or direct DB calls)."""
from datetime import datetime, timezone
from app.data import notifications_repo as repo

GRADE_NOTIFICATION_TYPE = "grades"


def _build_default_title(assignment_title: str | None) -> str:
    if assignment_title:
        return f"New grade published: {assignment_title}"
    return "New grade published"


def _build_default_message(
    course_name: str | None,
    course_id: str | None,
    assignment_title: str | None,
    assignment_id: str | None,
    grade: float | str | None,
) -> str:
    assignment_label = assignment_title or (f"assignment {assignment_id}" if assignment_id else None)
    course_label = course_name or (f"course {course_id}" if course_id else None)

    parts = []
    if assignment_label and course_label:
        parts.append(f"Your grade for {assignment_label} in {course_label}")
    elif assignment_label:
        parts.append(f"Your grade for {assignment_label}")
    elif course_label:
        parts.append(f"A new grade in {course_label}")
    else:
        parts.append("A new grade")

    if grade is not None:
        return f"{parts[0]} is {grade}."
    return f"{parts[0]} has been published."


def _build_default_link(course_id: str | None, assignment_id: str | None) -> str:
    if course_id and assignment_id:
        return f"/courses/{course_id}/assignments/{assignment_id}/grades"
    if assignment_id:
        return f"/assignments/{assignment_id}/grades"
    if course_id:
        return f"/courses/{course_id}/grades"
    return "/grades"


def create_grade_notification(
    user_id: str,
    course_id: str | None = None,
    assignment_id: str | None = None,
    course_name: str | None = None,
    assignment_title: str | None = None,
    grade: float | str | None = None,
    title: str | None = None,
    message: str | None = None,
    link_url: str | None = None,
) -> dict:
    """Create and store a grade notification if the student's preferences allow it.

    Note: While scheduled digest batching is deferred, preferences with frequency
    'daily' or 'weekly' still create an immediate in-app notification as long as
    in_app_enabled=True and frequency != 'none'.
    """
    preference = repo.get_user_preference(user_id, GRADE_NOTIFICATION_TYPE)

    # Matching 002_notification_preferences.sql defaults: in_app_enabled=True, frequency='immediate'
    if preference is None:
        in_app_enabled = True
        frequency = "immediate"
    else:
        in_app_enabled = bool(preference.get("in_app_enabled", True))
        frequency = preference.get("frequency", "immediate")

    # TODO(digest-scheduler): Currently 'daily' and 'weekly' still deliver immediately in-app;
    # batch digest scheduling is deferred to a future scheduler task.
    if not in_app_enabled or frequency == "none":
        return {
            "created": False,
            "skipped": True,
            "reason": "Skipped: user disabled in-app grade notifications or set frequency to 'none'.",
            "notification": None,
        }

    row = {
        "user_id": user_id,
        "notification_type": GRADE_NOTIFICATION_TYPE,
        "title": title.strip() if title and title.strip() else _build_default_title(assignment_title),
        "message": (
            message.strip()
            if message and message.strip()
            else _build_default_message(course_name, course_id, assignment_title, assignment_id, grade)
        ),
        "link_url": (
            link_url.strip()
            if link_url and link_url.strip()
            else _build_default_link(course_id, assignment_id)
        ),
        "course_id": course_id,
        "assignment_id": assignment_id,
        "grade": str(grade) if grade is not None else None,
    }

    saved = repo.insert_notification(row)
    return {
        "created": True,
        "skipped": False,
        "reason": None,
        "notification": saved,
    }


def get_user_notifications(
    user_id: str,
    unread_only: bool = False,
    limit: int = 50,
    access_token: str | None = None,
) -> list[dict]:
    return repo.list_notifications(
        user_id=user_id,
        unread_only=unread_only,
        limit=limit,
        access_token=access_token,
    )


def mark_as_read(
    notification_id: int,
    user_id: str,
    access_token: str | None = None,
) -> dict | None:
    read_at = datetime.now(timezone.utc).isoformat()
    return repo.mark_notification_read(
        notification_id=notification_id,
        user_id=user_id,
        read_at=read_at,
        access_token=access_token,
    )