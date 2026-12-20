from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel
import httpx
from app.data.supabase_client import SupabaseNotConfigured
from app.services import infra_check, user_import

router = APIRouter()


class CheckIn(BaseModel):
    message: str
    author: str = "anonymous"


@router.get("/ping")
def ping():
    return {"domain": "core", "pong": True}


def _wrap(fn):
    try:
        return fn()
    except SupabaseNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e))
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=502, detail=f"Supabase error: {e.response.text}")
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Cannot reach Supabase: {e}")


@router.post("/infra-check")
def post_check(body: CheckIn):
    return _wrap(lambda: infra_check.create_check(body.message, body.author))


@router.get("/infra-check")
def get_checks():
    return _wrap(lambda: infra_check.latest_checks())


# Task #205: upload a users CSV and get a read-only preview (nothing is saved).
# TODO task #240 (Yael): allow admins only, once role checks exist.
@router.post("/users/import/preview")
async def preview_users_import(file: UploadFile = File(...)):
    content = await file.read()
    try:
        return user_import.build_preview(content)
    except user_import.CsvFileError as e:
        raise HTTPException(status_code=400, detail=str(e))
