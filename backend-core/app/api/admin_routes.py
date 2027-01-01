"""Admin endpoints: CSV import (AB#205, AB#212) and account status (AB#209, AB#247).

Every endpoint requires an active admin (account_guard).
"""
import os
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from app.api.account_guard import admin_identity
from app.api.core_admin_routes import get_invitations, get_repository
from app.api.profile_routes import Identity
from app.data import admin_store, user_provisioning
from app.services import admin_service, user_admin, user_import
from app.services.import_report import CREATED_WITH_PENDING_INVITATION, NOT_ATTEMPTED, UNKNOWN

router = APIRouter(prefix="/admin")


def get_admin_store():
    """Returns the context manager factory; tests replace it with a fake."""
    return admin_store.admin_connection


def get_provisioner_factory():
    return user_provisioning.SupabaseUserProvisioner


def _unavailable():
    return HTTPException(status_code=503, detail="פעולות מנהל אינן זמינות כרגע (חסר חיבור שרת מהימן)")


async def _read_upload(file: UploadFile) -> bytes:
    content = await file.read(user_import.MAX_FILE_BYTES + 1)
    if len(content) > user_import.MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="הקובץ גדול מ-2MB")
    return content


def _existing_ids(content: bytes, connection) -> set[str]:
    return connection.existing_national_ids(user_import.national_ids_in_file(content))


def _trusted_import_enabled():
    return os.getenv("CORE_TRUSTED_IMPORT_ENABLED", "false").lower() == "true"


def _trusted_existing_ids(content, admin):
    return set(admin.existing_ids(sorted(user_import.national_ids_in_file(content))))


def _trusted_preview(content, actor_id, repository):
    with repository.authorized(actor_id) as admin:
        return user_import.build_preview(content, _trusted_existing_ids(content, admin))


def _run_trusted_import(content, actor_id, repository, invitations):
    with repository.authorized(actor_id) as admin:
        existing_ids = _trusted_existing_ids(content, admin)
        admin.check_import_ready()
    invitations.check_ready()

    def create_committed_user(row):
        try:
            result = admin_service.create_user(actor_id, row, repository, invitations)
        except (admin_service.AdminForbidden, admin_service.AdminUnavailable):
            return NOT_ATTEMPTED, "המשך הייבוא אינו זמין כרגע. השורה לא נשלחה ליצירה."
        if result["status"] == UNKNOWN:
            return UNKNOWN, "לא ניתן לאמת אם החשבון נוצר. נדרשת בדיקה לפני ניסיון חוזר."
        if result.get("invitation_status") == "pending":
            return CREATED_WITH_PENDING_INVITATION, "החשבון נוצר. שליחת ההזמנה לא אושרה ונדרשת בדיקה."
        return result["status"], ""

    return user_import.run_import(content, existing_ids, create_committed_user)


# The two import endpoints are "async" only to read the uploaded file. Everything after that
# is blocking work (database, Supabase Auth: up to 1,000 users, one by one). It runs in a
# thread, so the server keeps answering other requests meanwhile, including /health. If it
# ran directly in the async function, the whole server would freeze for the whole import,
# and the automatic recovery of AB#280 would see a dead server and restart it mid-import.


def _preview(content: bytes, connect) -> dict:
    with connect() as store:
        return user_import.build_preview(content, _existing_ids(content, store))


def _run_import(content: bytes, connect, provisioner_factory, admin_user_id) -> dict:
    with connect() as store:
        existing_ids = _existing_ids(content, store)

    def create_committed_user(row):
        # Each result is successful only AFTER its own transaction commits.
        # Auth is external: any SQL/transport/commit failure is uncertain.
        try:
            with connect(admin_user_id) as store:
                result = provisioner_factory(store).create_user(row)
            return result
        except user_admin.AccountUnavailable:
            return "unknown", (
                "לא ניתן לאמת אם החשבון נוצר או אם התפקיד נשמר. "
                "נדרשת בדיקת מנהלת לפני ניסיון חוזר; אין לייבא שורה זו אוטומטית."
            )

    return user_import.run_import(content, existing_ids, create_committed_user)


@router.post("/users/import/preview")
async def preview_users_import(file: UploadFile = File(...),
                               admin: Identity = Depends(admin_identity),
                               connect=Depends(get_admin_store),
                               repository=Depends(get_repository)):
    """AB#205: validate the file and show every row. Nothing is written."""
    content = await _read_upload(file)
    try:
        if _trusted_import_enabled():
            return await run_in_threadpool(_trusted_preview, content, admin.user_id, repository)
        return await run_in_threadpool(_preview, content, connect)
    except user_import.CsvFileError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except admin_service.AdminForbidden:
        raise HTTPException(status_code=403, detail="אין הרשאה לפעולה זו") from None
    except (admin_service.AdminUnavailable, user_admin.AccountUnavailable):
        raise _unavailable() from None


@router.post("/users/import")
async def run_users_import(file: UploadFile = File(...),
                           admin: Identity = Depends(admin_identity),
                           connect=Depends(get_admin_store),
                           provisioner_factory=Depends(get_provisioner_factory),
                           repository=Depends(get_repository),
                           invitations=Depends(get_invitations)):
    """AB#212: import the valid rows of the SAME file (validated again here) and return the report."""
    content = await _read_upload(file)
    try:
        if _trusted_import_enabled():
            return await run_in_threadpool(
                _run_trusted_import, content, admin.user_id, repository, invitations,
            )
        return await run_in_threadpool(_run_import, content, connect, provisioner_factory, admin.user_id)
    except user_import.CsvFileError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except admin_service.AdminForbidden:
        raise HTTPException(status_code=403, detail="אין הרשאה לפעולה זו") from None
    except (admin_service.AdminUnavailable, user_admin.AccountUnavailable):
        raise _unavailable() from None


@router.get("/users")
def search_users(q: str = Query("", max_length=100), admin: Identity = Depends(admin_identity),
                 connect=Depends(get_admin_store)):
    """AB#209: find a user by name, email or national ID."""
    try:
        with connect() as store:
            return {"users": user_admin.search(q, store)}
    except user_admin.AccountUnavailable:
        raise _unavailable() from None


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["active", "inactive"]


@router.put("/users/{user_id}/status")
def change_user_status(user_id: str, body: StatusChange, admin: Identity = Depends(admin_identity),
                       connect=Depends(get_admin_store)):
    """AB#209, AB#247: set active / inactive. Deactivation also signs the user out (AB#215)."""
    try:
        with connect(admin.user_id) as store:
            return user_admin.change_status(admin.user_id, user_id, body.status, store)
    except user_admin.UserNotFound:
        raise HTTPException(status_code=404, detail="המשתמש לא נמצא") from None
    except user_admin.CannotChangeStatus as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except user_admin.AccountUnavailable:
        raise _unavailable() from None
