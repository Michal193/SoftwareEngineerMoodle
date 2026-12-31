import hmac
import logging
import os
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator

from app.data import supabase_client
from app.data.activity_repo import ActivityLogPersistenceError
from app.data.supabase_client import SupabaseNotConfigured, UnauthorizedUser
from app.models.activity import ActivityLog, ActivityLogCreate, CourseEngagementSummary
from app.models.assignment_reminder import AssignmentReminderRunSummary
from app.models.course_analytics import CourseAnalytics, DashboardData
from app.models.notification_preference import (
    NotificationPreferencesPatchRequest,
    NotificationPreferencesResponse,
    NotificationPreferencesUpdateRequest,
)
from app.models.task import Task, TaskCreate, TaskStatus
from app.services import (
    activity_service,
    analytics_service,
    assignment_reminder_service,
    course_access_service,
    notification_preferences_service,
    notifications_service,
)

logger = logging.getLogger(__name__)
router = APIRouter()
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedUser:
    user_id: str
    token: str


class CourseEnrollmentVerificationUnavailable(Exception):
    pass


class CourseAuthorizationUnavailable(Exception):
    pass


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> AuthenticatedUser:
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    token = credentials.credentials
    try:
        user = supabase_client.get_user_from_token(token)
    except UnauthorizedUser as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        ) from exc
    except Exception:
        logger.exception("Unexpected error verifying user token")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error",
        )

    user_id = user.get("id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identity",
        )
    return AuthenticatedUser(user_id=str(user_id), token=token)


def verify_lecturer_course_access(
    user_id: str,
    course_id: str,
    user_token: str,
) -> bool:
    try:
        return course_access_service.verify_lecturer_course_access(
            user_id,
            course_id,
            user_token,
        )
    except course_access_service.CourseAccessVerificationUnavailable as exc:
        raise CourseAuthorizationUnavailable from exc


def require_lecturer_course_access(
    course_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    try:
        authorized = verify_lecturer_course_access(
            current_user.user_id,
            course_id,
            current_user.token,
        )
    except (
        CourseAuthorizationUnavailable,
        course_access_service.CourseAccessVerificationUnavailable,
        SupabaseNotConfigured,
        httpx.HTTPError,
    ) as exc:
        raise HTTPException(
            status_code=503,
            detail="Course authorization verification unavailable",
        ) from exc

    if authorized is not True:
        raise HTTPException(
            status_code=403,
            detail="Lecturer is not authorized for this course",
        )
    return current_user


def verify_student_course_enrollment(
    student_id: str,
    course_id: str,
    user_token: str,
) -> bool:
    """Fail closed until Core/Courses exposes an authoritative enrollment check."""
    raise CourseEnrollmentVerificationUnavailable


def require_student_course_enrollment(
    current_user: AuthenticatedUser,
    course_id: str,
) -> None:
    try:
        enrolled = verify_student_course_enrollment(
            current_user.user_id,
            course_id,
            current_user.token,
        )
    except (
        CourseEnrollmentVerificationUnavailable,
        SupabaseNotConfigured,
        httpx.HTTPError,
    ) as exc:
        raise HTTPException(
            status_code=503,
            detail="Course enrollment verification unavailable",
        ) from exc

    if enrolled is not True:
        raise HTTPException(
            status_code=403,
            detail="Student is not enrolled in this course",
        )


# Core's authoritative roles (stored in Core's public.profiles table, not JWT app_metadata.role):
# ("student", "lecturer", "teaching_assistant", "admin").
# Course access is verified through the Core and Courses service APIs above.
CORE_AUTHORITATIVE_ROLES = ("student", "lecturer", "teaching_assistant", "admin")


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


def get_bearer_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing bearer token")
    return token


def get_authenticated_user(token: str = Depends(get_bearer_token)) -> dict:
    user = _wrap(lambda: supabase_client.get_authenticated_user(token))
    if not user or not user.get("id"):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def get_current_user_id(user: dict = Depends(get_authenticated_user)) -> str:
    try:
        return str(UUID(str(user["id"])))
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid user identity in token")


def _get_configured_internal_service_key() -> str | None:
    key = os.getenv("INTERNAL_SERVICE_KEY", "").strip()
    if not key or "your_" in key.lower():
        return None
    return key


def require_internal_service_key(
    x_internal_service_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    """Enforce fail-closed service-to-service authorization for grade notification creation.

    Core stores authoritative roles ('student', 'lecturer', 'teaching_assistant', 'admin')
    in Core's public.profiles table rather than JWT app_metadata.role, and neither Core's
    role-lookup REST endpoint nor Courses' course/lecturer/enrollment APIs exist yet.
    Per CLAUDE.md service boundaries, backend-analytics must never query public.profiles
    directly, so direct user/lecturer Bearer calls fail closed (403) and only internal
    service callers with a valid X-Internal-Service-Key are permitted.
    """
    expected_key = _get_configured_internal_service_key()

    if x_internal_service_key is not None:
        cleaned = x_internal_service_key.strip()
        if not expected_key or not cleaned or not hmac.compare_digest(cleaned, expected_key):
            raise HTTPException(
                status_code=403,
                detail="Invalid or unconfigured internal service key",
            )
        return

    if authorization and authorization.startswith("Bearer ") and authorization.removeprefix("Bearer ").strip():
        raise HTTPException(
            status_code=403,
            detail=(
                "Direct user/lecturer grade notification creation is disabled until Core exposes "
                "role verification (student, lecturer, teaching_assistant, admin) and "
                "backend-courses enforces lecturer-course-student authorization; invoke internally "
                "using X-Internal-Service-Key."
            ),
        )

    raise HTTPException(status_code=401, detail="Missing authentication credentials")


@router.get("/ping")
def ping():
    return analytics_service.ping()


@router.post(
    "/activity",
    response_model=ActivityLog,
    status_code=status.HTTP_201_CREATED,
)
def create_activity_log(
    payload: ActivityLogCreate,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    require_student_course_enrollment(current_user, payload.course_id)
    try:
        return activity_service.log_student_activity(
            payload,
            authenticated_student_id=current_user.user_id,
            user_token=current_user.token,
        )
    except activity_service.ActivityStudentMismatch as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except activity_service.InvalidActivity as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except ActivityLogPersistenceError as exc:
        logger.error("Supabase returned an invalid activity log response")
        raise HTTPException(status_code=502, detail="Database returned an invalid response") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Supabase request failed") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase") from exc
    except Exception:
        logger.exception("Failed to log student activity")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get(
    "/courses/{course_id}/engagement",
    response_model=CourseEngagementSummary,
)
def get_course_engagement(
    course_id: str,
    lecturer: AuthenticatedUser = Depends(require_lecturer_course_access),
):
    try:
        return activity_service.get_material_engagement_metrics(
            course_id,
            user_token=lecturer.token,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except ActivityLogPersistenceError as exc:
        logger.error("Supabase returned an invalid activity log response")
        raise HTTPException(status_code=502, detail="Database returned an invalid response") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Supabase request failed") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase") from exc
    except Exception:
        logger.exception("Failed to retrieve engagement metrics for course %s", course_id)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/courses/{course_id}/analytics", response_model=CourseAnalytics)
def get_course_analytics(
    course_id: str,
    lecturer: AuthenticatedUser = Depends(require_lecturer_course_access),
):
    try:
        return analytics_service.get_course_analytics(
            course_id,
            user_token=lecturer.token,
        )
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Supabase request failed") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase") from exc
    except Exception:
        logger.exception("Failed to retrieve analytics for course %s", course_id)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/courses/{course_id}/dashboard", response_model=DashboardData)
def get_course_dashboard(
    course_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    require_student_course_enrollment(current_user, course_id)
    try:
        return analytics_service.get_dashboard_data(
            course_id=course_id,
            authenticated_student_id=current_user.user_id,
            user_token=current_user.token,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Supabase request failed") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Cannot reach Supabase") from exc
    except Exception:
        logger.exception("Failed to retrieve dashboard data for course %s", course_id)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/tasks", response_model=Task, status_code=201)
def create_task(
    payload: TaskCreate,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return analytics_service.create_task(
            payload,
            authenticated_student_id=current_user.user_id,
            user_token=current_user.token,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except Exception:
        logger.exception("Failed to create task")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/tasks", response_model=list[Task])
def list_tasks(
    student_id: Optional[str] = None,
    course_id: Optional[str] = None,
    status: Optional[TaskStatus] = None,
    open_only: bool = False,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return analytics_service.list_tasks(
            authenticated_student_id=current_user.user_id,
            student_id=student_id,
            course_id=course_id,
            status=status,
            open_only=open_only,
            user_token=current_user.token,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except Exception:
        logger.exception("Failed to list tasks")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.patch("/tasks/{task_id}/complete", response_model=Task)
def complete_task(
    task_id: int,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        task = analytics_service.complete_task(
            task_id,
            authenticated_student_id=current_user.user_id,
            user_token=current_user.token,
        )
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task
    except HTTPException:
        raise
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except Exception:
        logger.exception("Failed to complete task %s", task_id)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(
    task_id: int,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        deleted = analytics_service.delete_task(
            task_id,
            authenticated_student_id=current_user.user_id,
            user_token=current_user.token,
        )
        if not deleted:
            raise HTTPException(status_code=404, detail="Task not found")
    except HTTPException:
        raise
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except Exception:
        logger.exception("Failed to delete task %s", task_id)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post(
    "/notifications/grades",
    response_model=GradeNotificationResponse,
    description=(
        "Internal service-to-service endpoint to create an in-app grade notification for a "
        "student when their 'grades' preference allows it (in_app_enabled=true and "
        "frequency != 'none').\n\n"
        "- **Authorization (fail-closed)**: Requires a valid `X-Internal-Service-Key` header "
        "matched in constant time against a configured non-placeholder `INTERNAL_SERVICE_KEY`. "
        "Core's authoritative roles (`student`, `lecturer`, `teaching_assistant`, `admin`) live "
        "in Core's `public.profiles` table rather than JWT `app_metadata.role`, and Core role "
        "verification + Courses course/lecturer/enrollment endpoints are not yet available. "
        "Per `CLAUDE.md` service boundaries, `backend-analytics` never queries `public.profiles` "
        "directly, so direct Bearer-token requests are rejected with `403 Forbidden`.\n"
        "- **Preference frequency note**: `daily` and `weekly` preferences currently still "
        "create immediate in-app notifications while scheduled digest batching is deferred to a "
        "future scheduler task."
    ),
)
def create_grade_notification(
    body: GradeNotificationCreate,
    response: Response,
    _: None = Depends(require_internal_service_key),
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


@router.get(
    "/notifications",
    response_model=list[NotificationOut],
    description=(
        "List the authenticated user's notifications ordered newest-first. Queries Supabase "
        "using the caller's Bearer JWT so PostgreSQL RLS enforces row ownership. Note: while "
        "scheduled digest batching is deferred, users with 'daily' or 'weekly' preferences "
        "still receive immediate in-app rows here when in_app_enabled=true."
    ),
)
def list_notifications(
    user_id: UUID | None = Query(default=None),
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    token: str = Depends(get_bearer_token),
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
            access_token=token,
        )
    )


@router.patch(
    "/notifications/{notification_id}/read",
    response_model=NotificationOut,
    description=(
        "Mark one of the authenticated user's notifications as read. Accepts no mutable content "
        "fields and updates only is_read=true and read_at using the caller's Bearer JWT so "
        "Supabase RLS and column-level privileges enforce ownership and read-only content."
    ),
)
def mark_notification_read(
    notification_id: int = Path(..., ge=1),
    user_id: UUID | None = Query(default=None),
    token: str = Depends(get_bearer_token),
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
            access_token=token,
        )
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return updated


def _wrap_preferences(fn):
    try:
        return fn()
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Database service unavailable") from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            raise HTTPException(status_code=401, detail="Invalid or expired token") from exc
        if exc.response.status_code == 403:
            raise HTTPException(
                status_code=403,
                detail="Not authorized to access notification preferences",
            ) from exc
        logger.warning(
            "Supabase notification_preferences request failed with status %s",
            exc.response.status_code,
        )
        raise HTTPException(status_code=502, detail="Supabase request failed") from exc
    except httpx.HTTPError as exc:
        logger.warning("Cannot reach Supabase for notification_preferences")
        raise HTTPException(status_code=502, detail="Cannot reach Supabase") from exc
    except ValueError as exc:
        logger.error("Invalid notification_preferences data returned by Supabase")
        raise HTTPException(status_code=502, detail="Database returned an invalid response") from exc
    except Exception:
        logger.exception("Unexpected error handling notification preferences")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get(
    "/notification-preferences",
    response_model=NotificationPreferencesResponse,
    description=(
        "Retrieve the authenticated user's personal notification preferences across all "
        "canonical notification types, merged with defaults when rows are not yet stored. "
        "Forwards the caller's Bearer JWT so Supabase RLS enforces row ownership."
    ),
)
def get_notification_preferences(
    user_id: UUID | None = Query(default=None),
    token: str = Depends(get_bearer_token),
    current_user_id: str = Depends(get_current_user_id),
):
    if user_id is not None and str(user_id) != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="Not authorized to access another user's notification preferences",
        )
    return _wrap_preferences(
        lambda: notification_preferences_service.get_user_preferences(
            current_user_id,
            access_token=token,
        )
    )


@router.put(
    "/notification-preferences",
    response_model=NotificationPreferencesResponse,
    description=(
        "Persist updates for one or more notification types for the authenticated user via "
        "idempotent upsert on (user_id, notification_type). Untouched types keep their "
        "existing saved or default values. Enforces Supabase RLS using the caller's Bearer JWT."
    ),
)
def update_notification_preferences(
    body: NotificationPreferencesUpdateRequest,
    user_id: UUID | None = Query(default=None),
    token: str = Depends(get_bearer_token),
    current_user_id: str = Depends(get_current_user_id),
):
    if user_id is not None and str(user_id) != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="Not authorized to modify another user's notification preferences",
        )
    return _wrap_preferences(
        lambda: notification_preferences_service.update_user_preferences(
            current_user_id,
            body.preferences,
            access_token=token,
        )
    )


@router.patch(
    "/notification-preferences",
    response_model=NotificationPreferencesResponse,
    description=(
        "Partially update individual channel or frequency fields on one or more notification "
        "types for the authenticated user without overwriting omitted fields or untouched types. "
        "Enforces Supabase RLS using the caller's Bearer JWT."
    ),
)
def patch_notification_preferences(
    body: NotificationPreferencesPatchRequest,
    user_id: UUID | None = Query(default=None),
    token: str = Depends(get_bearer_token),
    current_user_id: str = Depends(get_current_user_id),
):
    if user_id is not None and str(user_id) != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="Not authorized to modify another user's notification preferences",
        )
    return _wrap_preferences(
        lambda: notification_preferences_service.patch_user_preferences(
            current_user_id,
            body.preferences,
            access_token=token,
        )
    )


@router.post(
    "/reminders/assignments/run",
    response_model=AssignmentReminderRunSummary,
    description=(
        "Internal service-to-service endpoint to trigger a 24-hour assignment deadline "
        "reminder run immediately. Requires a valid X-Internal-Service-Key header; "
        "returns aggregate counts only (zero PII or other users' data)."
    ),
)
async def trigger_assignment_deadline_reminders(
    dry_run: bool = Query(default=False),
    _: None = Depends(require_internal_service_key),
):
    try:
        return await assignment_reminder_service.run_assignment_deadline_reminders(
            dry_run=dry_run,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        logger.exception("Manual assignment deadline reminder trigger failed")
        raise HTTPException(status_code=500, detail="Internal server error")