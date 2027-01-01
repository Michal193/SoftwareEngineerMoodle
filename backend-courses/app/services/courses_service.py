"""Business logic for course topics and learning materials."""

from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import urlencode
from uuid import uuid4

import httpx

from app.data import supabase_client
from app.services import authorization_service

MATERIALS_BUCKET = "course-materials"
SUBMISSIONS_BUCKET = "submissions"
MATERIAL_DOWNLOAD_TTL_SECONDS = 300
SUBMISSION_FILE_URL_TTL_SECONDS = 300


class TopicNotFound(Exception):
    pass


class MaterialUploadError(ValueError):
    pass


class MaterialNotFound(Exception):
    pass


class InvalidMaterialPath(Exception):
    pass


class StudentNotEnrolled(Exception):
    pass


class InvalidAssignment(Exception):
    pass


class InvalidQuiz(ValueError):
    pass


class QuizNotFound(Exception):
    pass


class NotCourseMember(Exception):
    pass


class InvalidSubmissionQuery(Exception):
    pass


class InvalidSubmissionStoragePath(Exception):
    pass


class AssignmentNotFound(Exception):
    pass


class AssignmentGuidelinesNotFound(Exception):
    pass


class InvalidAssignmentGuidelinesPath(Exception):
    pass


class SubmissionNotFound(Exception):
    pass


class AssignmentSubmissionAlreadyExists(Exception):
    pass


class AssignmentDeadlinePassed(Exception):
    pass


class InvalidSubmissionPath(Exception):
    pass


def ping() -> dict:
    return {"domain": "courses", "pong": True}


def _require_lecturer_course_access(
    course_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> None:
    if authorization_service.verify_lecturer_course_access(
        lecturer.lecturer_id,
        course_id,
        lecturer.access_token,
    ) is not True:
        raise authorization_service.LecturerNotAuthorized


def _validate_submission_storage_path(storage_path: object) -> str:
    if (
        not isinstance(storage_path, str)
        or not storage_path
        or storage_path != storage_path.strip()
        or storage_path.startswith("/")
        or "\\" in storage_path
        or any(segment in ("", ".", "..") for segment in storage_path.split("/"))
        or storage_path.split("/")[0] == "submissions"
    ):
        raise InvalidSubmissionStoragePath
    return storage_path


def get_assignment_submissions(
    course_id: str,
    assignment_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> list[dict]:
    if not isinstance(course_id, str) or not course_id.strip():
        raise InvalidSubmissionQuery("course_id must not be blank")
    if not isinstance(assignment_id, str) or not assignment_id.strip():
        raise InvalidSubmissionQuery("assignment_id must not be blank")

    course_id = course_id.strip()
    assignment_id = assignment_id.strip()
    _require_lecturer_course_access(course_id, lecturer)

    rows = supabase_client.get_submissions(course_id, assignment_id, lecturer.access_token)
    submissions = []
    storage_paths = {}  # submission id -> its file in the storage
    for row in rows:
        if row.get("course_id") != course_id or row.get("assignment_id") != assignment_id:
            raise supabase_client.SupabaseResponseError(
                "Supabase returned a submission outside the requested course and assignment"
            )

        submission_id = row.get("id")
        student_id = row.get("student_id")
        student_name = row.get("student_name")
        submitted_at = row.get("submitted_at")
        if (
            not isinstance(submission_id, str)
            or not submission_id.strip()
            or not isinstance(student_id, str)
            or not student_id.strip()
            or not isinstance(student_name, str)
            or not student_name.strip()
            or not isinstance(submitted_at, (str, datetime))
        ):
            raise supabase_client.SupabaseResponseError(
                "Supabase returned an incomplete submission"
            )
        try:
            submitted_at_value = (
                datetime.fromisoformat(submitted_at.replace("Z", "+00:00"))
                if isinstance(submitted_at, str)
                else submitted_at
            )
        except ValueError as exc:
            raise supabase_client.SupabaseResponseError(
                "Supabase returned an invalid submission timestamp"
            ) from exc
        if submitted_at_value.tzinfo is None or submitted_at_value.utcoffset() is None:
            raise supabase_client.SupabaseResponseError(
                "Supabase returned a submission timestamp without a timezone"
            )

        storage_path = row.get("storage_path")
        if storage_path:
            storage_path = _validate_submission_storage_path(storage_path)
            storage_paths[submission_id] = storage_path
        elif row.get("file_url"):
            raise supabase_client.SupabaseResponseError(
                "Submission is missing a storage path for a fresh signed URL"
            )

        file_name = row.get("file_name")
        if file_name is not None and (
            not isinstance(file_name, str) or not file_name.strip()
        ):
            raise supabase_client.SupabaseResponseError(
                "Supabase returned an invalid submission file name"
            )
        if storage_path and file_name is None:
            raise supabase_client.SupabaseResponseError(
                "Supabase returned a submission file without a name"
            )

        submissions.append(
            {
                "id": submission_id,
                "assignment_id": assignment_id,
                "course_id": course_id,
                "student_id": student_id,
                "student_name": student_name,
                "file_name": file_name,
                "submitted_at": submitted_at_value,
                "file_url": None,
            }
        )

    # One request signs all the files, so a large class does not wait for one request per student.
    file_urls = supabase_client.create_signed_submission_urls(
        list(storage_paths.values()),
        SUBMISSION_FILE_URL_TTL_SECONDS,
        lecturer.access_token,
    )
    for submission in submissions:
        submission["file_url"] = file_urls.get(storage_paths.get(submission["id"]))
    return submissions


def create_submission_download(
    submission_id: str,
    reader: authorization_service.LecturerPrincipal | authorization_service.StudentPrincipal,
) -> dict:
    if not isinstance(submission_id, str) or not submission_id.strip():
        raise InvalidSubmissionQuery("submission_id must not be blank")

    submission = supabase_client.get_submission(submission_id.strip(), reader.access_token)
    if submission is None:
        raise SubmissionNotFound

    course_id = submission.get("course_id")
    if not isinstance(course_id, str) or not course_id.strip():
        raise supabase_client.SupabaseResponseError(
            "Supabase returned a submission without a course"
        )
    if isinstance(reader, authorization_service.StudentPrincipal):
        if submission.get("student_id") != reader.student_id:
            raise SubmissionNotFound
        if authorization_service.verify_student_enrollment(reader, course_id) is not True:
            raise StudentNotEnrolled
    else:
        _require_lecturer_course_access(course_id, reader)

    storage_path = _validate_submission_storage_path(submission.get("storage_path"))
    file_name = submission.get("file_name")
    if not isinstance(file_name, str) or not file_name.strip():
        raise supabase_client.SupabaseResponseError(
            "Supabase returned a submission without a file name"
        )

    expires_in = SUBMISSION_FILE_URL_TTL_SECONDS
    download_url = supabase_client.create_signed_submission_url(
        storage_path,
        expires_in,
        reader.access_token,
    )
    return {
        "download_url": download_url,
        "file_name": file_name,
        "expires_in": expires_in,
    }


def create_topic(
    course_id: str,
    title: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    _require_lecturer_course_access(course_id, lecturer)
    title = title.strip()
    if not title:
        raise ValueError("Topic title cannot be empty")

    existing_topics_query = urlencode(
        {
            "select": "title",
            "course_id": f"eq.{course_id}",
        }
    )
    existing_topics = supabase_client.select(
        "topics", existing_topics_query, access_token=lecturer.access_token
    )
    normalized_title = title.casefold()
    if any(
        str(topic.get("title", "")).strip().casefold() == normalized_title
        for topic in existing_topics
    ):
        raise ValueError("כבר קיים נושא בשם זה בקורס")

    rows = supabase_client.insert(
        "topics",
        {"course_id": course_id, "title": title},
        access_token=lecturer.access_token,
    )
    if not rows:
        raise RuntimeError("Supabase did not return the created topic")
    return rows[0]


def list_my_courses(user: authorization_service.UserPrincipal) -> list[dict]:
    """The user's courses, each with her role in that course."""
    rows = supabase_client.select_as_user("course_catalog", user.access_token, {
        "select": "id,title,course_memberships!inner(role)",
        "course_memberships.user_id": f"eq.{user.user_id}",
        "order": "title.asc,id.asc",
        "limit": 200,
    })
    try:
        return [
            {"id": row["id"], "title": row["title"], "role": row["course_memberships"][0]["role"]}
            for row in rows
        ]
    except (KeyError, IndexError, TypeError) as exc:
        raise supabase_client.SupabaseResponseError("Invalid course data") from exc


def _require_course_membership(course_id: str, user: authorization_service.UserPrincipal) -> None:
    if authorization_service.verify_course_membership(user, course_id) is not True:
        raise NotCourseMember


def list_topics(course_id: str, user: authorization_service.UserPrincipal) -> list[dict]:
    _require_course_membership(course_id, user)
    query = urlencode(
        {
            "select": "*",
            "course_id": f"eq.{course_id}",
            "order": "created_at.asc",
        }
    )
    return supabase_client.select("topics", query, access_token=user.access_token)


def list_materials(course_id: str, user: authorization_service.UserPrincipal) -> list[dict]:
    _require_course_membership(course_id, user)
    query = urlencode(
        {
            "select": "*",
            "course_id": f"eq.{course_id}",
            "order": "created_at.asc",
        }
    )
    return supabase_client.select("materials", query, access_token=user.access_token)


def upload_material(
    course_id: str,
    title: str,
    topic_id: str | None,
    file_name: str,
    content_type: str,
    content: bytes,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    _require_lecturer_course_access(course_id, lecturer)

    clean_course_id = course_id.strip()
    clean_title = title.strip()
    if not clean_course_id:
        raise MaterialUploadError("Course ID is required")
    if not clean_title:
        raise MaterialUploadError("Material title is required")
    if not content:
        raise MaterialUploadError("The uploaded file is empty")

    clean_topic_id = topic_id.strip() if topic_id else None
    if clean_topic_id:
        topic_query = urlencode(
            {
                "select": "id",
                "id": f"eq.{clean_topic_id}",
                "course_id": f"eq.{clean_course_id}",
            }
        )
        if not supabase_client.select("topics", topic_query, access_token=lecturer.access_token):
            raise TopicNotFound

    material_id = str(uuid4())
    extension = file_name.rsplit(".", 1)[-1].lower()
    # The course folder ties the file to its course. The database checks it (AB#262).
    storage_path = f"{clean_course_id}/{material_id}.{extension}"
    supabase_client.upload_storage_object(
        MATERIALS_BUCKET,
        storage_path,
        content,
        content_type,
    )

    row = {
        "id": material_id,
        "course_id": clean_course_id,
        "topic_id": clean_topic_id,
        "title": clean_title,
        "file_name": file_name,
        "file_url": "",
        "storage_path": storage_path,
        "file_size_bytes": len(content),
        "content_type": content_type,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        rows = supabase_client.insert("materials", row, access_token=lecturer.access_token)
        if not rows:
            raise RuntimeError("Supabase did not return the saved material")
    except Exception:
        try:
            supabase_client.delete_storage_object(MATERIALS_BUCKET, storage_path)
        except Exception as cleanup_error:
            raise RuntimeError(
                "Material metadata failed to save and the uploaded object could not be removed"
            ) from cleanup_error
        raise
    return rows[0]


def assign_material_topic(
    material_id: str,
    topic_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    topic_id = topic_id.strip()
    if not topic_id:
        raise ValueError("Topic ID cannot be empty")

    material_query = urlencode({"select": "*", "id": f"eq.{material_id}"})
    materials = supabase_client.select(
        "materials", material_query, access_token=lecturer.access_token
    )
    if not materials:
        raise MaterialNotFound

    material = materials[0]
    _require_lecturer_course_access(material["course_id"], lecturer)

    topic_query = urlencode(
        {
            "select": "*",
            "id": f"eq.{topic_id}",
            "course_id": f"eq.{material['course_id']}",
        }
    )
    topics = supabase_client.select("topics", topic_query, access_token=lecturer.access_token)
    if not topics:
        raise TopicNotFound

    update_query = urlencode({"id": f"eq.{material_id}"})
    updated_materials = supabase_client.update(
        "materials",
        {"topic_id": topic_id},
        update_query,
        access_token=lecturer.access_token,
    )
    if not updated_materials:
        raise MaterialNotFound
    return updated_materials[0]


def create_assignment(
    course_id: str,
    assignment: dict,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    _require_lecturer_course_access(course_id, lecturer)

    title = assignment.get("title")
    instructions = assignment.get("instructions")
    due_date = assignment.get("due_date")
    if not isinstance(title, str) or not title.strip():
        raise InvalidAssignment("title must not be blank")
    if not isinstance(instructions, str) or not instructions.strip():
        raise InvalidAssignment("instructions must not be blank")
    if not isinstance(due_date, datetime):
        raise InvalidAssignment("due_date must be a datetime")

    topic_id = assignment.get("topic_id")
    if topic_id is not None and not isinstance(topic_id, str):
        raise InvalidAssignment("topic_id must be a string")
    topic_id = topic_id.strip() or None if topic_id else None
    if topic_id and not supabase_client.select_as_user("topics", lecturer.access_token, {
        "select": "id",
        "id": f"eq.{topic_id}",
        "course_id": f"eq.{course_id}",
    }):
        raise TopicNotFound

    row = {
        "id": str(uuid4()),
        "course_id": course_id,
        "topic_id": topic_id,
        "title": title.strip(),
        "instructions": instructions.strip(),
        "due_date": due_date.isoformat(),
        "created_by": lecturer.lecturer_id,
    }
    return supabase_client.create_assignment(row, lecturer.access_token)


def _validated_quiz_content(quiz: dict) -> tuple[str, list[dict]]:
    title = quiz.get("title")
    if not isinstance(title, str) or not title.strip():
        raise InvalidQuiz("title must not be blank")

    questions = quiz.get("questions")
    if not isinstance(questions, list) or not questions:
        raise InvalidQuiz("questions must contain at least one question")

    clean_questions = []
    for question_index, question in enumerate(questions):
        if not isinstance(question, dict):
            raise InvalidQuiz(f"questions[{question_index}] must be an object")
        question_text = question.get("question_text")
        if not isinstance(question_text, str) or not question_text.strip():
            raise InvalidQuiz(f"questions[{question_index}].question_text must not be blank")

        options = question.get("options")
        if not isinstance(options, list) or len(options) < 2:
            raise InvalidQuiz(f"questions[{question_index}] needs at least two options")

        clean_options = []
        correct_count = 0
        for option_index, option in enumerate(options):
            if not isinstance(option, dict):
                raise InvalidQuiz(
                    f"questions[{question_index}].options[{option_index}] must be an object"
                )
            option_text = option.get("option_text")
            if not isinstance(option_text, str) or not option_text.strip():
                raise InvalidQuiz(
                    f"questions[{question_index}].options[{option_index}].option_text "
                    "must not be blank"
                )
            is_correct = option.get("is_correct", False)
            if not isinstance(is_correct, bool):
                raise InvalidQuiz(
                    f"questions[{question_index}].options[{option_index}].is_correct "
                    "must be a boolean"
                )
            correct_count += is_correct
            clean_options.append({
                "option_text": option_text.strip(),
                "is_correct": is_correct,
            })

        if correct_count != 1:
            raise InvalidQuiz(
                f"questions[{question_index}] needs exactly one correct option"
            )
        clean_questions.append({
            "question_text": question_text.strip(),
            "options": clean_options,
        })

    return title.strip(), clean_questions


def create_quiz(
    course_id: str,
    quiz: dict,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    if not isinstance(course_id, str) or not course_id.strip():
        raise InvalidQuiz("course_id must not be blank")
    course_id = course_id.strip()
    _require_lecturer_course_access(course_id, lecturer)
    title, questions = _validated_quiz_content(quiz)
    return supabase_client.create_quiz(
        course_id,
        title,
        questions,
        lecturer.access_token,
    )


def list_quizzes(
    course_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> list[dict]:
    if not isinstance(course_id, str) or not course_id.strip():
        raise InvalidQuiz("course_id must not be blank")
    course_id = course_id.strip()
    _require_lecturer_course_access(course_id, lecturer)
    return supabase_client.list_quizzes(course_id, lecturer.access_token)


def get_quiz(
    course_id: str,
    quiz_id: str,
    lecturer: authorization_service.LecturerPrincipal,
) -> dict:
    if not isinstance(course_id, str) or not course_id.strip():
        raise InvalidQuiz("course_id must not be blank")
    if not isinstance(quiz_id, str) or not quiz_id.strip():
        raise InvalidQuiz("quiz_id must not be blank")
    course_id = course_id.strip()
    quiz_id = quiz_id.strip()
    _require_lecturer_course_access(course_id, lecturer)
    quiz = supabase_client.get_quiz(quiz_id, course_id, lecturer.access_token)
    if quiz is None:
        raise QuizNotFound
    return quiz


def list_assignments(course_id: str, user: authorization_service.UserPrincipal) -> list[dict]:
    _require_course_membership(course_id, user)
    return supabase_client.select_as_user("assignments", user.access_token, {
        "select": "*",
        "course_id": f"eq.{course_id}",
        "order": "due_date.asc,created_at.asc",
    })


def get_assignment(
    course_id: str,
    assignment_id: str,
    user: authorization_service.UserPrincipal,
) -> dict:
    _require_course_membership(course_id, user)
    assignment = supabase_client.get_assignment(
        assignment_id,
        course_id,
        user.access_token,
    )
    if assignment is None:
        raise AssignmentNotFound
    return assignment


def create_assignment_guidelines_download(
    course_id: str,
    assignment_id: str,
    user: authorization_service.UserPrincipal,
) -> dict:
    assignment = get_assignment(course_id, assignment_id, user)
    storage_path = assignment.get("guidelines_storage_path")
    if not isinstance(storage_path, str) or not storage_path.strip():
        raise AssignmentGuidelinesNotFound
    if storage_path != storage_path.strip():
        raise InvalidAssignmentGuidelinesPath

    path_segments = storage_path.split("/")
    if (
        storage_path.startswith("/")
        or "\\" in storage_path
        or any(segment in ("", ".", "..") for segment in path_segments)
        or path_segments[0] == "course-materials"
    ):
        raise InvalidAssignmentGuidelinesPath

    file_name = assignment.get("guidelines_file_name")
    if not isinstance(file_name, str) or not file_name.strip():
        raise InvalidAssignmentGuidelinesPath

    expires_in = MATERIAL_DOWNLOAD_TTL_SECONDS
    download_url = supabase_client.create_signed_material_url(
        storage_path,
        expires_in,
        user.access_token,
    )
    return {
        "download_url": download_url,
        "file_name": file_name,
        "expires_in": expires_in,
    }


def create_material_download(
    course_id: str,
    material_id: str,
    student: authorization_service.StudentPrincipal,
) -> dict:
    if authorization_service.verify_student_enrollment(student, course_id) is not True:
        raise StudentNotEnrolled

    material = supabase_client.get_material(material_id, course_id, student.access_token)
    if material is None:
        raise MaterialNotFound

    storage_path = material.get("storage_path") or material.get("file_path")
    if not isinstance(storage_path, str) or not storage_path or storage_path != storage_path.strip():
        raise InvalidMaterialPath

    path_segments = storage_path.split("/")
    if (
        storage_path.startswith("/")
        or "\\" in storage_path
        or any(segment in ("", ".", "..") for segment in path_segments)
        or path_segments[0] == "course-materials"
    ):
        raise InvalidMaterialPath

    file_name = material.get("file_name") or material.get("name") or PurePosixPath(storage_path).name
    if not isinstance(file_name, str) or not file_name.strip():
        raise InvalidMaterialPath

    expires_in = MATERIAL_DOWNLOAD_TTL_SECONDS
    download_url = supabase_client.create_signed_material_url(
        storage_path,
        expires_in,
        student.access_token,
    )
    return {
        "download_url": download_url,
        "file_name": file_name,
        "expires_in": expires_in,
    }


def _submission_path_segment(value: str) -> str:
    if (
        not value
        or value != value.strip()
        or value in {".", ".."}
        or "/" in value
        or "\\" in value
    ):
        raise InvalidSubmissionPath
    return value


def _submission_receipt(row: dict) -> dict:
    return {
        "submission_id": row["id"],
        "course_id": row["course_id"],
        "assignment_id": row["assignment_id"],
        "file_name": row["file_name"],
        "file_size_bytes": row["file_size_bytes"],
        "content_type": row["content_type"],
        "submitted_at": row["submitted_at"],
        "status": row["status"],
    }


def _is_past_due(assignment: dict) -> bool:
    try:
        due_date = datetime.fromisoformat(str(assignment.get("due_date")).replace("Z", "+00:00"))
        return datetime.now(timezone.utc) > due_date
    except (TypeError, ValueError) as exc:
        raise supabase_client.SupabaseResponseError("The assignment has an invalid due date") from exc


def _certainly_not_saved(error: Exception) -> bool:
    """True only when the database refused the submission, or was never reached.

    After a timeout or a broken answer the submission may already be saved.
    """
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code < 500
    return isinstance(
        error,
        (
            supabase_client.SubmissionAlreadyExists,
            supabase_client.SubmissionDeadlinePassed,
            supabase_client.SupabaseNotConfigured,
            httpx.ConnectError,
            httpx.ConnectTimeout,
        ),
    )


def submit_assignment(
    course_id: str,
    assignment_id: str,
    student: authorization_service.StudentPrincipal,
    file_name: str,
    content_type: str,
    content: bytes,
) -> dict:
    if authorization_service.verify_student_enrollment(student, course_id) is not True:
        raise StudentNotEnrolled

    assignment = supabase_client.get_assignment(
        assignment_id,
        course_id,
        student.access_token,
    )
    if assignment is None:
        raise AssignmentNotFound
    # Saves a needless upload. The database checks the due date again when it saves.
    if _is_past_due(assignment):
        raise AssignmentDeadlinePassed

    safe_course_id = _submission_path_segment(course_id)
    safe_assignment_id = _submission_path_segment(assignment_id)
    safe_student_id = _submission_path_segment(student.student_id)
    submission_id = str(uuid4())
    extension = file_name.rsplit(".", 1)[-1].lower()
    storage_path = (
        f"{safe_course_id}/{safe_assignment_id}/"
        f"{safe_student_id}/{submission_id}.{extension}"
    )

    supabase_client.upload_storage_object(
        SUBMISSIONS_BUCKET,
        storage_path,
        content,
        content_type,
    )

    row = {
        "id": submission_id,
        "course_id": course_id,
        "assignment_id": assignment_id,
        "student_id": student.student_id,
        "file_name": file_name,
        "storage_path": storage_path,
        "file_size_bytes": len(content),
        "content_type": content_type,
    }
    try:
        saved = supabase_client.create_submission(row, student.access_token)
    except Exception as exc:
        if not _certainly_not_saved(exc):
            # Deleting the file now could leave a saved submission without its file.
            stored = supabase_client.get_student_submission(
                course_id, assignment_id, student.student_id, student.access_token
            )
            if stored is not None and stored["id"] == submission_id:
                return _submission_receipt(stored)
            raise
        try:
            supabase_client.delete_storage_object(SUBMISSIONS_BUCKET, storage_path)
        except Exception as cleanup_error:
            raise RuntimeError(
                "The submission was not saved and its uploaded file could not be removed"
            ) from cleanup_error
        if isinstance(exc, supabase_client.SubmissionAlreadyExists):
            raise AssignmentSubmissionAlreadyExists from exc
        if isinstance(exc, supabase_client.SubmissionDeadlinePassed):
            raise AssignmentDeadlinePassed from exc
        raise
    return _submission_receipt(saved)


def get_my_submission(
    course_id: str,
    assignment_id: str,
    student: authorization_service.StudentPrincipal,
) -> dict:
    if authorization_service.verify_student_enrollment(student, course_id) is not True:
        raise StudentNotEnrolled

    assignment = supabase_client.get_assignment(
        assignment_id,
        course_id,
        student.access_token,
    )
    if assignment is None:
        raise AssignmentNotFound

    row = supabase_client.get_student_submission(
        course_id,
        assignment_id,
        student.student_id,
        student.access_token,
    )
    if row is None:
        raise SubmissionNotFound
    return _submission_receipt(row)
