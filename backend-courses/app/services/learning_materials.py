from io import BytesIO
from pathlib import PurePosixPath

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.data import supabase_client as storage
from app.services import authorization_service, courses_service

SUPPORTED = {".txt", ".md", ".csv", ".pdf"}
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_TEXT_LENGTH = 50_000
MAX_PDF_PAGES = 30


class UnsupportedMaterial(Exception):
    pass


class UnreadableMaterial(Exception):
    pass


def list_courses(student: authorization_service.StudentPrincipal) -> list[dict]:
    return storage.select_as_user("course_catalog", student.access_token, {
        "select": "id,title,course_memberships!inner(role)",
        "course_memberships.role": "eq.student",
        "order": "title.asc,id.asc",
        "limit": 200,
    })


def list_materials(course_id: str, student: authorization_service.StudentPrincipal) -> list[dict]:
    if not authorization_service.verify_student_enrollment(student, course_id):
        raise courses_service.StudentNotEnrolled
    return storage.select_as_user("materials", student.access_token, {
        "select": "id,title,file_name,topic:topics(id,title)",
        "course_id": f"eq.{course_id}",
        "order": "title.asc,id.asc",
        "limit": 500,
    })


def read_text(file_name: str, raw: bytes) -> str:
    extension = PurePosixPath(file_name).suffix.lower()
    try:
        if extension == ".pdf":
            pdf = PdfReader(BytesIO(raw))
            if len(pdf.pages) > MAX_PDF_PAGES:
                raise storage.MaterialFileTooLarge
            pages = []
            length = 0
            for page in pdf.pages:
                text = page.extract_text() or ""
                length += len(text) + 1
                if length > MAX_TEXT_LENGTH:
                    raise storage.MaterialFileTooLarge
                pages.append(text)
            text = "\n".join(pages)
        else:
            text = raw.decode("utf-8-sig")
    except (UnicodeError, PyPdfError, ValueError) as error:
        raise UnreadableMaterial from error
    if len(text) > MAX_TEXT_LENGTH:
        raise storage.MaterialFileTooLarge
    if not text.strip():
        raise UnreadableMaterial
    return text.strip()


def material_text(course_id: str, material_id: str, student: authorization_service.StudentPrincipal) -> str:
    signed = courses_service.create_material_download(course_id, material_id, student)
    if PurePosixPath(signed["file_name"]).suffix.lower() not in SUPPORTED:
        raise UnsupportedMaterial
    raw = storage.download_material_bytes(signed["download_url"], MAX_FILE_BYTES)
    return read_text(signed["file_name"], raw)
