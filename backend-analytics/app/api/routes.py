from uuid import UUID
import httpx
from fastapi import APIRouter, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, Field
from app.data.supabase_client import SupabaseNotConfigured
from app.services import analytics_service, notifications_service

router = APIRouter()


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


@router.get("/ping")
def ping():
    return analytics_service.ping()


@router.post("/notifications/grades", response_model=GradeNotificationResponse)
def create_grade_notification(body: GradeNotificationCreate, response: Response):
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
    user_id: UUID = Query(...),
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
):
    return _wrap(
        lambda: notifications_service.get_user_notifications(
            user_id=str(user_id),
            unread_only=unread_only,
            limit=limit,
        )
    )


@router.patch("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: int = Path(..., ge=1),
    user_id: UUID | None = Query(default=None),
):
    updated = _wrap(
        lambda: notifications_service.mark_as_read(
            notification_id=notification_id,
            user_id=str(user_id) if user_id is not None else None,
        )
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return updated
