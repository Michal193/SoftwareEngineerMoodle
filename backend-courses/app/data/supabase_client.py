"""Data layer: thin wrapper over Supabase REST and Storage APIs."""

import os
import time
from datetime import datetime
from threading import Lock
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from uuid import UUID

import httpx


class SupabaseNotConfigured(Exception):
    pass


class SupabaseResponseError(Exception):
    pass


class SubmissionAlreadyExists(Exception):
    pass


class SubmissionDeadlinePassed(Exception):
    pass


class SupabaseDependencyUnavailable(Exception):
    pass


def _config() -> tuple[str, str]:
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_KEY", "")
    if not url or not key or "your_" in url or "your_" in key:
        raise SupabaseNotConfigured("The database connection is not configured")
    return url.rstrip("/"), key


# Supabase limits password sign-ins, so the uploader's token is reused until shortly before it expires.
_uploader_lock = Lock()
_uploader_session: dict = {}


def _forget_uploader_token() -> None:
    with _uploader_lock:
        _uploader_session.clear()


def _storage_config() -> tuple[str, str, str]:
    url, key = _config()
    email = os.getenv("SUPABASE_STORAGE_USER_EMAIL", "")
    password = os.getenv("SUPABASE_STORAGE_USER_PASSWORD", "")
    if not email or not password or "your_" in email or "your_" in password:
        raise SupabaseNotConfigured(
            "The backend-only Supabase Storage uploader credentials are missing"
        )

    with _uploader_lock:  # many uploads that start together share one sign-in
        user = (url, email, password)
        if _uploader_session.get("user") != user or time.monotonic() >= _uploader_session["valid_until"]:
            token, lifetime = _sign_in_uploader(url, key, email, password)
            _uploader_session.update(user=user, token=token, valid_until=time.monotonic() + lifetime - 60)
        return url, key, _uploader_session["token"]


def _sign_in_uploader(url: str, key: str, email: str, password: str) -> tuple[str, float]:
    response = httpx.post(
        f"{url}/auth/v1/token?grant_type=password",
        json={"email": email, "password": password},
        headers={"apikey": key, "Content-Type": "application/json"},
        timeout=10,
    )
    response.raise_for_status()
    session = response.json()
    app_metadata = (session.get("user") or {}).get("app_metadata") or {}
    access_token = session.get("access_token")
    if (
        app_metadata.get("storage_role") != "course_materials_uploader"
        or not access_token
    ):
        raise SupabaseNotConfigured(
            "The configured Supabase user is not authorized for course-material Storage"
        )
    lifetime = session.get("expires_in")
    return access_token, lifetime if isinstance(lifetime, (int, float)) else 0


def _headers(key: str) -> dict[str, str]:
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def insert(table: str, row: dict, access_token: str | None = None) -> list:
    url, key = _config()
    headers = _headers(key)
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    response = httpx.post(
        f"{url}/rest/v1/{table}",
        json=row,
        headers=headers,
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def select(
    table: str,
    query: str = "select=*",
    access_token: str | None = None,
) -> list:
    url, key = _config()
    headers = _headers(key)
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    response = httpx.get(
        f"{url}/rest/v1/{table}?{query}",
        headers=headers,
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def update(table: str, row: dict, query: str, access_token: str | None = None) -> list:
    url, key = _config()
    headers = _headers(key)
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    response = httpx.patch(
        f"{url}/rest/v1/{table}?{query}",
        json=row,
        headers=headers,
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def upload_storage_object(
    bucket: str,
    path: str,
    content: bytes,
    content_type: str,
) -> None:
    url, key, access_token = _storage_config()
    object_path = quote(path, safe="/")
    response = httpx.post(
        f"{url}/storage/v1/object/{quote(bucket, safe='')}/{object_path}",
        content=content,
        headers={
            "apikey": key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": content_type,
            "x-upsert": "false",
        },
        timeout=30,
    )
    if response.is_error:
        _forget_uploader_token()  # it may have been revoked: the next call signs in again
    response.raise_for_status()


def delete_storage_object(bucket: str, path: str) -> None:
    url, key, access_token = _storage_config()
    response = httpx.request(
        "DELETE",
        f"{url}/storage/v1/object/{quote(bucket, safe='')}",
        json={"prefixes": [path]},
        headers={
            "apikey": key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        timeout=10,
    )
    if response.is_error:
        _forget_uploader_token()  # it may have been revoked: the next call signs in again
    response.raise_for_status()


def create_assignment(row: dict, access_token: str) -> dict:
    try:
        rows = insert("assignments", row, access_token=access_token)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid assignment response") from exc
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise SupabaseResponseError("Supabase returned an invalid assignment response")
    return rows[0]


# Added to the quizzes table by 202612300004_team1_quiz_publish.sql (AB#270).
QUIZ_PUBLISH_FIELDS = "is_published,opens_at,closes_at,published_at,results_published"


def _validate_quiz_response(quiz: object) -> dict:
    quiz_fields = {"id", "course_id", "title", "created_by", "created_at", "questions"}
    question_fields = {"id", "quiz_id", "question_text", "position", "created_at", "options"}
    option_fields = {"id", "question_id", "option_text", "is_correct", "position", "created_at"}
    if not isinstance(quiz, dict) or not quiz_fields.issubset(quiz):
        raise SupabaseResponseError("Supabase returned an invalid quiz response")
    if not isinstance(quiz["questions"], list):
        raise SupabaseResponseError("Supabase returned an invalid quiz response")
    for question in quiz["questions"]:
        if not isinstance(question, dict) or not question_fields.issubset(question):
            raise SupabaseResponseError("Supabase returned an invalid quiz response")
        if not isinstance(question["options"], list):
            raise SupabaseResponseError("Supabase returned an invalid quiz response")
        for option in question["options"]:
            if not isinstance(option, dict) or not option_fields.issubset(option):
                raise SupabaseResponseError("Supabase returned an invalid quiz response")
            if not isinstance(option["is_correct"], bool):
                raise SupabaseResponseError("Supabase returned an invalid quiz response")
    return quiz


def create_quiz(course_id: str, title: str, questions: list[dict], access_token: str) -> dict:
    url, key = _config()
    response = httpx.post(
        f"{url}/rest/v1/rpc/create_course_quiz",
        json={
            "p_course_id": course_id,
            "p_title": title,
            "p_questions": questions,
        },
        headers={
            "apikey": key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        timeout=10,
    )
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid quiz response") from exc
    return _validate_quiz_response(payload)


def list_quizzes(course_id: str, access_token: str) -> list[dict]:
    rows = select_as_user(
        "quizzes",
        access_token,
        {
            "select": f"id,course_id,title,created_by,created_at,{QUIZ_PUBLISH_FIELDS}",
            "course_id": f"eq.{course_id}",
            "order": "created_at.desc,id.asc",
        },
    )
    required_fields = {"id", "course_id", "title", "created_by", "created_at"}
    if any(
        not required_fields.issubset(row) or row["course_id"] != course_id
        for row in rows
    ):
        raise SupabaseResponseError("Supabase returned an invalid quiz list")
    return rows


def get_quiz(quiz_id: str, course_id: str, access_token: str) -> dict | None:
    try:
        rows = select_as_user(
            "quizzes",
            access_token,
            {
                # "questions:" and "options:" rename the nested tables in the answer.
                "select": (
                    f"id,course_id,title,created_by,created_at,{QUIZ_PUBLISH_FIELDS},"
                    "questions:quiz_questions(id,quiz_id,question_text,position,created_at,"
                    "options:quiz_options(id,question_id,option_text,is_correct,position,created_at))"
                ),
                "id": f"eq.{quiz_id}",
                "course_id": f"eq.{course_id}",
                "questions.order": "position.asc",
                "questions.options.order": "position.asc",
                "limit": "1",
            },
        )
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid quiz response") from exc
    if not rows:
        return None
    quiz = _validate_quiz_response(rows[0])
    if quiz["id"] != quiz_id or quiz["course_id"] != course_id:
        raise SupabaseResponseError("Supabase returned a quiz outside the requested course")
    return quiz


def get_material(
    material_id: str,
    course_id: str,
    access_token: str | None = None,
) -> dict | None:
    query = urlencode(
        {
            "select": "*",
            "id": f"eq.{material_id}",
            "course_id": f"eq.{course_id}",
            "limit": "1",
        }
    )
    try:
        rows = select("materials", query, access_token=access_token)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid material response") from exc
    if not isinstance(rows, list) or (rows and not isinstance(rows[0], dict)):
        raise SupabaseResponseError("Supabase returned an invalid material response")
    return rows[0] if rows else None


def get_submission(submission_id: str, access_token: str) -> dict | None:
    query = urlencode(
        {
            "select": "*",
            "id": f"eq.{submission_id}",
            "limit": "1",
        }
    )
    try:
        rows = select("submissions", query, access_token=access_token)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid submission response") from exc
    if not isinstance(rows, list) or (rows and not isinstance(rows[0], dict)):
        raise SupabaseResponseError("Supabase returned an invalid submission response")
    return rows[0] if rows else None


def get_submissions(
    course_id: str,
    assignment_id: str,
    access_token: str,
) -> list[dict]:
    query = urlencode(
        {
            "select": "*",
            "course_id": f"eq.{course_id}",
            "assignment_id": f"eq.{assignment_id}",
            "order": "submitted_at.desc",
        }
    )
    try:
        rows = select("submissions", query, access_token=access_token)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid submissions response") from exc
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise SupabaseResponseError("Supabase returned an invalid submissions response")
    return rows


def _encode_storage_path(storage_path: str, bucket_name: str) -> str:
    if (
        not isinstance(storage_path, str)
        or not storage_path
        or storage_path != storage_path.strip()
        or storage_path.startswith("/")
        or "\\" in storage_path
    ):
        raise SupabaseResponseError("Supabase storage path is invalid")

    segments = storage_path.split("/")
    if any(segment in ("", ".", "..") for segment in segments) or segments[0] == bucket_name:
        raise SupabaseResponseError("Supabase storage path is invalid")
    return "/".join(quote(segment, safe="") for segment in segments)


def _normalize_submission_signed_url(signed_url: str, base_url: str) -> str:
    try:
        parsed = urlsplit(signed_url)
        base = urlsplit(base_url)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid signed URL") from exc

    if base.scheme != "https":
        raise SupabaseResponseError("Supabase storage must use HTTPS")

    if parsed.scheme or parsed.netloc:
        try:
            same_host = parsed.hostname == base.hostname and parsed.port == base.port
        except ValueError as exc:
            raise SupabaseResponseError("Supabase returned an invalid signed URL") from exc
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or not same_host
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise SupabaseResponseError("Supabase returned an unexpected signed URL")
        return signed_url

    if parsed.path.startswith("/storage/v1/"):
        path = parsed.path
    elif parsed.path.startswith("/"):
        path = f"/storage/v1{parsed.path}"
    else:
        path = f"/storage/v1/{parsed.path}"

    return urlunsplit((base.scheme, base.netloc, path, parsed.query, parsed.fragment))


def validate_submission_file_url(file_url: str) -> str:
    url, _ = _config()
    try:
        parsed = urlsplit(file_url)
        base = urlsplit(url)
        same_host = parsed.hostname == base.hostname and parsed.port == base.port
    except (TypeError, ValueError) as exc:
        raise SupabaseResponseError("Submission file URL is invalid") from exc

    if (
        parsed.scheme != "https"
        or base.scheme != "https"
        or not parsed.netloc
        or not same_host
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise SupabaseResponseError("Submission file URL is not an allowed HTTPS URL")
    return file_url


def create_signed_submission_url(
    storage_path: str,
    expires_in: int,
    access_token: str,
) -> str:
    url, key = _config()
    encoded_path = _encode_storage_path(storage_path, "submissions")
    endpoint = f"{url}/storage/v1/object/sign/submissions/{encoded_path}"
    headers = _headers(key)
    headers["Authorization"] = f"Bearer {access_token}"
    response = httpx.post(
        endpoint,
        json={"expiresIn": expires_in},
        headers=headers,
        timeout=10,
    )
    response.raise_for_status()

    try:
        payload = response.json()
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid signing response") from exc
    if not isinstance(payload, dict):
        raise SupabaseResponseError("Supabase returned an invalid signing response")

    signed_url = payload.get("signedURL") or payload.get("signedUrl")
    if not isinstance(signed_url, str) or not signed_url:
        raise SupabaseResponseError("Supabase signing response did not contain a signed URL")
    normalized_url = _normalize_submission_signed_url(signed_url, url)
    parsed_url = urlsplit(normalized_url)
    if (
        not parsed_url.path.startswith("/storage/v1/object/sign/submissions/")
        or not parsed_url.query
    ):
        raise SupabaseResponseError("Supabase returned an unexpected submission signed URL")
    return normalized_url


def create_signed_submission_urls(
    storage_paths: list[str],
    expires_in: int,
    access_token: str,
) -> dict[str, str]:
    """Sign many files in one request (US 116). A file that cannot be signed is left out."""
    if not storage_paths:
        return {}
    url, key = _config()
    encoded_paths = {path: _encode_storage_path(path, "submissions") for path in storage_paths}
    headers = _headers(key)
    headers["Authorization"] = f"Bearer {access_token}"
    response = httpx.post(
        f"{url}/storage/v1/object/sign/submissions",
        json={"expiresIn": expires_in, "paths": list(encoded_paths)},
        headers=headers,
        timeout=10,
    )
    response.raise_for_status()

    try:
        items = response.json()
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid signing response") from exc
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise SupabaseResponseError("Supabase returned an invalid signing response")

    signed_urls = {}
    for item in items:
        path, signed_url = item.get("path"), item.get("signedURL")
        if item.get("error") or not isinstance(signed_url, str) or path not in encoded_paths:
            continue
        # Only the token is taken from the answer: the address is always our own project's.
        token = urlsplit(signed_url).query
        if not token:
            raise SupabaseResponseError("Supabase returned an unexpected submission signed URL")
        signed_urls[path] = _normalize_submission_signed_url(
            f"/object/sign/submissions/{encoded_paths[path]}?{token}", url
        )
    return signed_urls


def get_assignment(
    assignment_id: str,
    course_id: str,
    access_token: str,
) -> dict | None:
    try:
        rows = select_as_user(
            "assignments",
            access_token,
            {
                "select": "*",
                "id": f"eq.{assignment_id}",
                "course_id": f"eq.{course_id}",
                "limit": "1",
            },
        )
    except httpx.HTTPStatusError as error:
        body = error.response.text.lower()
        if error.response.status_code == 404 and (
            "pgrst205" in body or "could not find the table" in body
        ):
            raise SupabaseDependencyUnavailable(
                "The assignments table is not available"
            ) from error
        raise
    if not rows:
        return None
    if not {"id", "course_id", "due_date"}.issubset(rows[0]):
        raise SupabaseResponseError("Supabase returned an invalid assignment response")
    return rows[0]


def create_submission(row: dict, access_token: str) -> dict:
    url, key = _config()
    response = httpx.post(
        f"{url}/rest/v1/rpc/create_assignment_submission",
        json={
            "p_id": row["id"],
            "p_course_id": row["course_id"],
            "p_assignment_id": row["assignment_id"],
            "p_student_id": row["student_id"],
            "p_file_name": row["file_name"],
            "p_storage_path": row["storage_path"],
            "p_file_size_bytes": row["file_size_bytes"],
            "p_content_type": row["content_type"],
        },
        headers={
            "apikey": key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        timeout=10,
    )
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        try:
            details = response.json()
        except ValueError:
            details = {}
        # These messages are raised by create_assignment_submission in the database.
        message = details.get("message") if isinstance(details, dict) else None
        if message == "Student already submitted this assignment":
            raise SubmissionAlreadyExists from error
        if message == "The assignment due date has passed":
            raise SubmissionDeadlinePassed from error
        raise

    try:
        payload = response.json()
    except ValueError as error:
        raise SupabaseResponseError("Supabase returned an invalid submission response") from error
    if isinstance(payload, list) and len(payload) == 1 and isinstance(payload[0], dict):
        payload = payload[0]
    required_fields = {
        "id",
        "course_id",
        "assignment_id",
        "student_id",
        "file_name",
        "storage_path",
        "file_size_bytes",
        "content_type",
        "submitted_at",
        "status",
    }
    if not isinstance(payload, dict) or not required_fields.issubset(payload):
        raise SupabaseResponseError("Supabase returned an invalid submission response")
    return payload


def get_student_submission(
    course_id: str,
    assignment_id: str,
    student_id: str,
    access_token: str,
) -> dict | None:
    rows = select_as_user(
        "submissions",
        access_token,
        {
            "select": (
                "id,course_id,assignment_id,student_id,file_name,"
                "file_size_bytes,content_type,submitted_at,status"
            ),
            "course_id": f"eq.{course_id}",
            "assignment_id": f"eq.{assignment_id}",
            "student_id": f"eq.{student_id}",
            "order": "submitted_at.desc",
            "limit": "1",
        },
    )
    if not rows:
        return None
    required_fields = {
        "id",
        "course_id",
        "assignment_id",
        "student_id",
        "file_name",
        "file_size_bytes",
        "content_type",
        "submitted_at",
        "status",
    }
    if not required_fields.issubset(rows[0]):
        raise SupabaseResponseError("Supabase returned an invalid submission response")
    return rows[0]


def get_authenticated_user(token: str) -> str | None:
    url, key = _config()
    response = httpx.get(
        f"{url}/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        timeout=5,
    )
    if response.status_code in (401, 403):
        return None
    response.raise_for_status()
    try:
        user_id = str(UUID(response.json()["id"]))
        if os.getenv("CORE_EMAIL_2FA_ENABLED") == "true":
            assurance = httpx.post(f"{url}/rest/v1/rpc/core_session_allowed", json={},
                                   headers={"apikey": key, "Authorization": f"Bearer {token}"}, timeout=5)
            if assurance.status_code in (401, 403):
                return None
            assurance.raise_for_status()
            if assurance.json() is not True:
                return None
        return user_id
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise SupabaseResponseError("Auth did not return a valid user") from error


def select_as_user(table: str, token: str, params: dict) -> list[dict]:
    url, key = _config()
    response = httpx.get(
        f"{url}/rest/v1/{table}",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
        params=params,
        timeout=5,
    )
    response.raise_for_status()
    try:
        rows = response.json()
    except ValueError as error:
        raise SupabaseResponseError("Invalid course data") from error
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise SupabaseResponseError("Invalid course data")
    return rows


def select_grade_audit_logs(
    token: str,
    submission_id: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
    before: int | None,
    limit: int,
) -> list[dict]:
    params = {"select": "*", "order": "id.desc", "limit": limit}
    if submission_id is not None:
        params["submission_id"] = f"eq.{submission_id}"
    if before is not None:
        params["id"] = f"lt.{before}"
    # Two conditions on the same column: httpx sends a list as a repeated parameter.
    created_at = []
    if date_from is not None:
        created_at.append(f"gte.{date_from.isoformat()}")
    if date_to is not None:
        created_at.append(f"lt.{date_to.isoformat()}")
    if created_at:
        params["created_at"] = created_at
    return select_as_user("grade_audit_logs", token, params)


class MaterialFileTooLarge(Exception):
    pass


def download_material_bytes(signed_url: str, max_bytes: int) -> bytes:
    # The URL already passed the signing adapter's same-host check.
    with httpx.stream("GET", signed_url, timeout=8, follow_redirects=False) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_bytes(chunk_size=65536):
            if len(content) + len(chunk) > max_bytes:
                raise MaterialFileTooLarge
            content.extend(chunk)
    return bytes(content)


def create_signed_material_url(storage_path: str, expires_in: int, access_token: str) -> str:
    url, key = _config()
    encoded_path = "/".join(quote(segment, safe="") for segment in storage_path.split("/"))
    endpoint = f"{url}/storage/v1/object/sign/course-materials/{encoded_path}"
    headers = _headers(key)
    headers["Authorization"] = f"Bearer {access_token}"
    response = httpx.post(
        endpoint,
        json={"expiresIn": expires_in},
        headers=headers,
        timeout=10,
    )
    response.raise_for_status()

    try:
        payload = response.json()
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid signing response") from exc

    if not isinstance(payload, dict):
        raise SupabaseResponseError("Supabase returned an invalid signing response")
    signed_url = payload.get("signedURL") or payload.get("signedUrl")
    if not isinstance(signed_url, str) or not signed_url:
        raise SupabaseResponseError("Supabase signing response did not contain a signed URL")

    try:
        parsed = urlsplit(signed_url)
    except ValueError as exc:
        raise SupabaseResponseError("Supabase returned an invalid signed URL") from exc
    if parsed.scheme or parsed.netloc:
        base = urlsplit(url)
        try:
            same_host = parsed.hostname == base.hostname and parsed.port == base.port
        except ValueError as exc:
            raise SupabaseResponseError("Supabase returned an invalid signed URL") from exc
        if (
            parsed.scheme != "https"
            or base.scheme != "https"
            or parsed.scheme != base.scheme
            or not same_host
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise SupabaseResponseError("Supabase returned an unexpected signed URL")
        return signed_url

    if parsed.path.startswith("/storage/v1/"):
        path = parsed.path
    elif parsed.path.startswith("/"):
        path = f"/storage/v1{parsed.path}"
    else:
        path = f"/storage/v1/{parsed.path}"

    base = urlsplit(url)
    return urlunsplit((base.scheme, base.netloc, path, parsed.query, parsed.fragment))
