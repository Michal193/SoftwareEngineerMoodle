"""Data layer: get the file of a submitted assignment.

Submissions belong to backend-courses, so we call its REST API and never read its
tables. That API does not exist yet (tasks 221, 223, 232). Until it does, set
SUBMISSIONS_MOCK=true in .env to work with the demo files below.

Expected contract (to agree with the courses team):
  GET {COURSES_SERVICE_URL}/api/courses/submissions/{id}/file
  -> 200 with the file bytes and  Content-Disposition: attachment; filename="..."
"""
import os
import re

import httpx

MOCK_FILES = {
    "demo-1": ("answer.txt", "Demo answer: a stack is last in, first out.".encode()),
    "demo-image": ("photo.png", b"\x89PNG not a document"),
}


class SubmissionNotFound(Exception):
    pass


class SubmissionForbidden(Exception):
    pass


def get_submission_file(submission_id: str, token: str) -> tuple[str, bytes]:
    """Return (file name, file content) of a submission."""
    if os.getenv("SUBMISSIONS_MOCK", "").lower() == "true":
        if submission_id not in MOCK_FILES:
            raise SubmissionNotFound(submission_id)
        return MOCK_FILES[submission_id]

    base = os.getenv("COURSES_SERVICE_URL", "http://backend-courses:8001").rstrip("/")
    # The user's token is forwarded, so backend-courses can check course access.
    response = httpx.get(
        f"{base}/api/courses/submissions/{submission_id}/file",
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
    )
    if response.status_code == 404:
        raise SubmissionNotFound(submission_id)
    if response.status_code == 403:
        raise SubmissionForbidden(submission_id)
    response.raise_for_status()

    match = re.search(r'filename="?([^";]+)', response.headers.get("content-disposition", ""))
    return (match.group(1) if match else ""), response.content
