"""Data layer: get the file of a submitted assignment.

Submissions belong to backend-courses, so we call its REST API and never read its
tables. Contract agreed with the courses team (same pattern as materials, US 52):

  1. GET {COURSES_SERVICE_URL}/api/courses/submissions/{id}/download
     with the user's Bearer token. backend-courses checks the course access.
     -> 200 {"download_url": "...", "file_name": "...", "expires_in": 300}
  2. GET download_url (a signed Supabase Storage URL), without the user's token.

The endpoint is not implemented in backend-courses yet. For a local demo without it,
set SUBMISSIONS_MOCK=true in .env.
"""
import os
from urllib.parse import quote, urlsplit

import httpx

MAX_FILE_BYTES = 5 * 1024 * 1024

MOCK_FILES = {
    "demo-1": ("answer.txt", "Demo answer: a stack is last in, first out.".encode()),
    "demo-image": ("photo.png", b"\x89PNG not a document"),
}


class SubmissionNotAuthenticated(Exception):
    pass


class SubmissionNotFound(Exception):
    pass


class SubmissionForbidden(Exception):
    pass


class SubmissionFileMissing(Exception):
    pass


class SubmissionFileTooLarge(Exception):
    pass


class CoursesUnavailable(Exception):
    pass


class InvalidCoursesResponse(Exception):
    pass


def get_submission_file(submission_id: str, token: str) -> tuple[str, bytes]:
    """Return (file name, file content) of a submission."""
    if os.getenv("SUBMISSIONS_MOCK", "").lower() == "true":
        if submission_id not in MOCK_FILES:
            raise SubmissionNotFound(submission_id)
        return MOCK_FILES[submission_id]

    file_name, download_url = _get_download_link(submission_id, token)
    return file_name, _download(download_url)


def _get_download_link(submission_id: str, token: str) -> tuple[str, str]:
    base = os.getenv("COURSES_SERVICE_URL", "http://backend-courses:8001").rstrip("/")
    response = httpx.get(
        f"{base}/api/courses/submissions/{quote(submission_id, safe='')}/download",
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
    )
    if response.status_code == 401:
        raise SubmissionNotAuthenticated()
    if response.status_code == 403:
        raise SubmissionForbidden(submission_id)
    if response.status_code == 404:
        raise SubmissionNotFound(submission_id)
    if response.status_code == 503:
        raise CoursesUnavailable()
    response.raise_for_status()

    try:
        data = response.json()
        file_name, download_url = data["file_name"], data["download_url"]
    except (ValueError, KeyError, TypeError):
        raise InvalidCoursesResponse() from None
    if not isinstance(download_url, str) or not download_url:
        raise SubmissionFileMissing(submission_id)
    if not isinstance(file_name, str) or not file_name:
        raise InvalidCoursesResponse()
    return file_name, download_url


def _download(download_url: str) -> bytes:
    # Only download from our own Supabase project, never from an arbitrary address.
    try:
        target, trusted = urlsplit(download_url), urlsplit(os.getenv("SUPABASE_URL", ""))
    except ValueError:
        raise InvalidCoursesResponse() from None
    if (not target.netloc or (target.scheme, target.netloc) != (trusted.scheme, trusted.netloc)
            or not target.path.startswith("/storage/v1/object/sign/")):
        raise InvalidCoursesResponse()

    with httpx.stream("GET", download_url, timeout=15, follow_redirects=False) as response:
        if response.status_code == 404:
            raise SubmissionFileMissing()
        if response.status_code == 400:
            # Supabase Storage answers 400 with "not_found" in the body for a missing object.
            if "not_found" in response.read().decode("utf-8", "replace"):
                raise SubmissionFileMissing()
        if response.status_code != 200:
            raise InvalidCoursesResponse()
        content = bytearray()
        for chunk in response.iter_bytes():
            content += chunk
            if len(content) > MAX_FILE_BYTES:
                raise SubmissionFileTooLarge()
    return bytes(content)
