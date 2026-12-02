import hmac
import os
from uuid import UUID
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, Field, field_validator
from app.data import supabase_client
from app.data.supabase_client import SupabaseNotConfigured
from app.services import analytics_service, notifications_service

router = APIRouter()

ALLOWED_PRODUCER_ROLES = {"lecturer", "instructor", "admin", "service_role"}


class GradeNotificationCreate(BaseModel):
    user_id: UUID
    course_id: str | None = None
    assignment_id: str | None = None
    course_name: str | None = None
    assignment_title: str | None = None
    grade: int | float | str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    message: str | None = Field(default=None, min_length=1, max_length=1000)
    link_url: str | None = Field(default=None, max_length=500)

    @field_validator("link_url")
    @classmethod
    def validate_relative_link_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.startswith("/") or cleaned.startswith("//"):
            raise ValueError("link_url must be a relative internal path starting with '/'")
        return cleaned


class NotificationOut(BaseModel):
    id: int
    user_id: str
    notification_type: str
    title: str
    message: str
    link_url: str | None = None
    course_id: str | None = None
    assignment_id: str | None = None
    grade: str | None = None
    is_read: bool
    read_at: str | None = None
    created_at: str


class GradeNotificationResponse(BaseModel):
    created: bool
    skipped: bool
    reason: str | None = None
    notification: NotificationOut | None = None


def _wrap(fn):
    try:
        return fn()
    except SupabaseNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e))
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=502, detail=f"Supabase error: {e.response.text}")
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Cannot reach Supabase: {e}")


def get_authenticated_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing bearer token")

    user = _wrap(lambda: supabase_client.get_authenticated_user(token))
    if not user or not user.get("id"):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def get_current_user_id(user: dict = Depends(get_authenticated_user)) -> str:
    try:
        return str(UUID(str(user["id"])))
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid user identity in token")


def _extract_user_role(user: dict) -> str:
    app_role = (user.get("app_metadata") or {}).get("role")
    user_role = (user.get("user_metadata") or {}).get("role")
    return str(app_role or user_role or user.get("role") or "").lower()


def require_notification_producer(
    x_internal_service_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    expected_keys = [
        k
        for k in (os.getenv("INTERNAL_SERVICE_KEY"), os.getenv("SUPABASE_SERVICE_ROLE_KEY"))
        if k
    ]
    if x_internal_service_key and any(
        hmac.compare_digest(x_internal_service_key, k) for k in expected_keys
    ):
        return

    user = get_authenticated_user(authorization)
    role = _extract_user_role(user)
    if role not in ALLOWED_PRODUCER_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Only authorized services, lecturers, or admins can create grade notifications",
        )


@router.get("/ping")
def ping():
    return analytics_service.ping()


@router.post("/notifications/grades", response_model=GradeNotificationResponse)
def create_grade_notification(
    body: GradeNotificationCreate,
    response: Response,
    _: None = Depends(require_notification_producer),
):
    result = _wrap(
        lambda: notifications_service.create_grade_notification(
            user_id=str(body.user_id),
            course_id=body.course_id,
            assignment_id=body.assignment_id,
            course_name=body.course_name,
            assignment_title=body.assignment_title,
            grade=body.grade,
            title=body.title,
            message=body.message,
            link_url=body.link_url,
        )
    )
    response.status_code = status.HTTP_201_CREATED if result["created"] else status.HTTP_200_OK
    return result


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    user_id: UUID | None = Query(default=None),
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    current_user_id: str = Depends(get_current_user_id),
):
    if user_id is not None and str(user_id) != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="Not authorized to access another user's notifications",
        )
    return _wrap(
        lambda: notifications_service.get_user_notifications(
            user_id=current_user_id,
            unread_only=unread_only,
            limit=limit,
        )
    )


@router.patch("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: int = Path(..., ge=1),
    user_id: UUID | None = Query(default=None),
    current_user_id: str = Depends(get_current_user_id),
):
    if user_id is not None and str(user_id) != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="Not authorized to modify another user's notifications",
        )
    updated = _wrap(
        lambda: notifications_service.mark_as_read(
            notification_id=notification_id,
            user_id=current_user_id,
        )
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return updated