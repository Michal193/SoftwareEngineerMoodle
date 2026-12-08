import logging
from dataclasses import dataclass
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.data import supabase_client
from app.data.supabase_client import SupabaseNotConfigured, UnauthorizedUser
from app.models.task import Task, TaskCreate, TaskStatus
from app.services import analytics_service

logger = logging.getLogger(__name__)
router = APIRouter()
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedUser:
    user_id: str
    token: str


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


@router.get("/ping")
def ping():
    return analytics_service.ping()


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