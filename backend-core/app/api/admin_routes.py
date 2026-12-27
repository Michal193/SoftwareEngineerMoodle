"""Admin endpoints: CSV import (AB#205, AB#212) and account status (AB#209, AB#247).

Layers: these routes -> services (user_import, user_admin) -> data (admin_store,
user_provisioning). Every endpoint requires an active admin (account_guard).
"""
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from app.api.account_guard import admin_identity
from app.api.profile_routes import Identity
from app.data import admin_store, user_provisioning
from app.services import user_admin, user_import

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
                               connect=Depends(get_admin_store)):
    """AB#205: validate the file and show every row. Nothing is written."""
    content = await _read_upload(file)
    try:
        return await run_in_threadpool(_preview, content, connect)
    except user_import.CsvFileError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except user_admin.AccountUnavailable:
        raise _unavailable() from None


@router.post("/users/import")
async def run_users_import(file: UploadFile = File(...),
                           admin: Identity = Depends(admin_identity),
                           connect=Depends(get_admin_store),
                           provisioner_factory=Depends(get_provisioner_factory)):
    """AB#212: import the valid rows of the SAME file (validated again here) and return the report."""
    content = await _read_upload(file)
    try:
        return await run_in_threadpool(_run_import, content, connect, provisioner_factory, admin.user_id)
    except user_import.CsvFileError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except user_admin.AccountUnavailable:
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
