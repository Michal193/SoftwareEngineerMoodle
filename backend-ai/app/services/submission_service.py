"""Business logic of task 141: get a submitted file and prepare its text for analysis.

Nothing is saved or changed, and nothing is sent to the AI here. Before any AI
call the text must go through the anonymization of task 142.
"""
import asyncio
import io
import zipfile
from xml.etree import ElementTree

from pypdf import PdfReader

import httpx

from app.data import submission_repository, supabase_client

ALLOWED_ROLES = {"teaching_assistant", "lecturer", "admin"}
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TEXT_LENGTH = 50_000
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class NotAuthenticated(Exception):
    pass


class NotAllowed(Exception):
    pass


class UnsupportedFile(Exception):
    pass


class FileTooLarge(Exception):
    pass


class UnreadableFile(Exception):
    pass


def check_reviewer(token: str) -> None:
    """Only a teaching assistant, lecturer or admin may start a review."""
    user_id = asyncio.run(supabase_client.verified_user_id(token))
    if user_id is None:
        raise NotAuthenticated()
    # The role comes from Core (public.profiles), never from the token's metadata.
    try:
        rows = supabase_client.select_as_user("profiles", token, {
            "select": "role,status", "id": f"eq.{user_id}", "limit": 1,
        })
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 401:
            raise NotAuthenticated() from None
        if error.response.status_code == 403:
            # Core refused to show this profile: the user is not allowed, so answer 403 (not 502).
            raise NotAllowed() from None
        raise
    profile = rows[0] if len(rows) == 1 and isinstance(rows[0], dict) else None
    if not profile or profile.get("status") != "active" or profile.get("role") not in ALLOWED_ROLES:
        raise NotAllowed()


def _docx_text(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        # A small zip can unpack to a huge file, so check the size first.
        if archive.getinfo("word/document.xml").file_size > MAX_FILE_BYTES:
            raise FileTooLarge()
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    return "\n".join(
        "".join(node.text or "" for node in paragraph.iter(f"{WORD_NS}t"))
        for paragraph in root.iter(f"{WORD_NS}p")
    )


def extract_text(file_name: str, content: bytes) -> str:
    """Return the text of a .txt, .docx or .pdf file."""
    if len(content) > MAX_FILE_BYTES:
        raise FileTooLarge()

    extension = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if extension not in ("txt", "docx", "pdf"):
        raise UnsupportedFile()

    try:
        if extension == "txt":
            text = content.decode("utf-8-sig")
        elif extension == "docx":
            text = _docx_text(content)
        else:
            text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(content)).pages)
    except FileTooLarge:
        raise
    except Exception as error:  # a damaged file must give a clear error, not a crash
        raise UnreadableFile() from error

    text = text.strip()
    if not text:
        raise UnreadableFile()
    if len(text) > MAX_TEXT_LENGTH:
        raise FileTooLarge()
    return text


def prepare_submission(submission_id: str, token: str) -> dict:
    """Check the reviewer, get the file and extract its text."""
    check_reviewer(token)
    file_name, content = submission_repository.get_submission_file(submission_id, token)
    return {"file_name": file_name, "text": extract_text(file_name, content)}
