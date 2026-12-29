"""Business rules of the feedback review (task 157, US 87)."""
from uuid import UUID

from app.data import feedback_repository as repository


class NotTeachingStaff(Exception):
    pass


class FeedbackNotFound(Exception):
    pass


class AlreadyApproved(Exception):
    pass


class MissingScore(Exception):
    pass


class SaveFailed(Exception):
    pass


def list_feedback(token: str, status: str | None = None, submission_id: str | None = None) -> list:
    # No role check: RLS gives staff the feedback of their courses and a student only her approved feedback.
    filters = {}
    if status:
        filters["status"] = f"eq.{status}"
    if submission_id:
        filters["submission_id"] = f"eq.{submission_id}"
    return repository.list_feedback(token, filters)


def get_feedback(token: str, feedback_id: int) -> dict:
    rows = repository.list_feedback(token, {"id": f"eq.{feedback_id}"})
    if not rows:
        raise FeedbackNotFound
    return rows[0]


def _require_staff(token: str, course_id: str) -> None:
    if not repository.is_course_staff(token, course_id):
        raise NotTeachingStaff


def create_draft(token: str, draft: dict) -> dict:
    _require_staff(token, draft["course_id"])
    return _saved(repository.insert_feedback(token, draft))


def edit(token: str, feedback_id: int, changes: dict) -> dict:
    _require_open(token, feedback_id)
    return _saved(repository.update_feedback(token, feedback_id, changes))


def approve(token: str, feedback_id: int) -> dict:
    if _require_open(token, feedback_id)["score"] is None:
        raise MissingScore
    return _saved(repository.update_feedback(token, feedback_id, {"status": "approved"}))


def reject(token: str, feedback_id: int) -> dict:
    _require_open(token, feedback_id)
    return _saved(repository.update_feedback(token, feedback_id, {"status": "rejected"}))


def _require_open(token: str, feedback_id: int) -> dict:
    """The feedback exists, the user is staff of its course, and it is not approved yet."""
    feedback = get_feedback(token, feedback_id)
    _require_staff(token, feedback["course_id"])
    if feedback["status"] == "approved":
        raise AlreadyApproved
    return feedback


def _saved(rows: list) -> dict:
    # Never report success if the database did not return the saved row.
    if not rows:
        raise SaveFailed
    return rows[0]


def _submission_sort_key(row: dict) -> tuple:
    sub_id = row.get("submission_id")
    try:
        numeric_sub_id = int(sub_id)
    except (TypeError, ValueError):
        numeric_sub_id = -1
    return (
        str(row.get("created_at") or ""),
        numeric_sub_id,
        str(sub_id or ""),
    )


def get_submission_feedback_bundle(
    token: str,
    assignment_id: str,
    student_id: str | UUID,
    submission_id: str | None = None,
) -> dict:
    student_key = str(student_id)
    filters = {
        "assignment_id": f"eq.{assignment_id}",
        "student_id": f"eq.{student_key}",
    }
    if submission_id is not None:
        filters["submission_id"] = f"eq.{submission_id}"

    entries = repository.list_submission_feedback(token, filters)
    if not entries:
        raise FeedbackNotFound

    if submission_id is not None:
        target_submission_id = str(submission_id)
        scoped_entries = [
            row for row in entries if str(row.get("submission_id")) == target_submission_id
        ]
    else:
        latest_entry = max(entries, key=_submission_sort_key)
        target_submission_id = latest_entry.get("submission_id")
        scoped_entries = [
            row
            for row in entries
            if str(row.get("submission_id")) == str(target_submission_id)
        ]

    if not scoped_entries:
        raise FeedbackNotFound

    feedback_ids = [row["id"] for row in scoped_entries if row.get("id") is not None]
    scoped_feedback_id_set = set(feedback_ids)
    attachments = repository.list_feedback_attachments(token, feedback_ids)

    attachments_by_feedback: dict[int, list] = {}
    for att in attachments:
        fid = att.get("feedback_id")
        if fid is not None and fid in scoped_feedback_id_set:
            attachments_by_feedback.setdefault(fid, []).append(att)

    lecturer_feedback = []
    ai_feedback = []
    for row in scoped_entries:
        enriched = {**row, "attachments": attachments_by_feedback.get(row.get("id"), [])}
        if row.get("source_type") == "ai":
            ai_feedback.append(enriched)
        else:
            lecturer_feedback.append(enriched)

    course_id = next(
        (row.get("course_id") for row in scoped_entries if row.get("course_id") is not None),
        None,
    )

    return {
        "assignment_id": assignment_id,
        "student_id": student_key,
        "submission_id": submission_id if submission_id is not None else target_submission_id,
        "course_id": course_id,
        "lecturer_feedback": lecturer_feedback,
        "ai_feedback": ai_feedback,
    }