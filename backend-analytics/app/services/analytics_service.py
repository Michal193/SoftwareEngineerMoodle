from typing import Optional
from urllib.parse import quote
from app.data import supabase_client
from app.models.task import Task, TaskCreate, TaskStatus


def _encode_filter_value(value: str) -> str:
    """Safely URL-encode a PostgREST filter parameter value."""
    return quote(str(value), safe="")


def ping() -> dict:
    return {"domain": "analytics", "pong": True}


def create_task(
    payload: TaskCreate,
    authenticated_student_id: str,
    user_token: Optional[str] = None,
) -> Task:
    if payload.student_id and payload.student_id != authenticated_student_id:
        raise PermissionError("Cannot create tasks for another student")

    row = payload.model_dump(mode="json")
    row["student_id"] = authenticated_student_id
    inserted = supabase_client.insert("tasks", row, user_token=user_token)
    return Task(**inserted[0])


def list_tasks(
    authenticated_student_id: str,
    student_id: Optional[str] = None,
    course_id: Optional[str] = None,
    status: Optional[TaskStatus] = None,
    open_only: bool = False,
    user_token: Optional[str] = None,
) -> list[Task]:
    if student_id and student_id != authenticated_student_id:
        raise PermissionError("Cannot access another student's tasks")

    filters = [
        "select=*",
        f"student_id=eq.{_encode_filter_value(authenticated_student_id)}",
    ]
    if course_id:
        filters.append(f"course_id=eq.{_encode_filter_value(course_id)}")
    if status:
        filters.append(f"status=eq.{_encode_filter_value(status)}")
    elif open_only:
        filters.append("status=neq.completed")

    query = "&".join(filters)
    rows = supabase_client.select("tasks", query=query, user_token=user_token)
    return [Task(**r) for r in rows]


def _get_owned_task(
    task_id: int,
    authenticated_student_id: str,
    user_token: Optional[str] = None,
) -> Optional[Task]:
    encoded_id = _encode_filter_value(str(task_id))
    rows = supabase_client.select(
        "tasks",
        query=f"select=*&id=eq.{encoded_id}",
        user_token=user_token,
    )
    if not rows:
        return None
    task = Task(**rows[0])
    if task.student_id != authenticated_student_id:
        raise PermissionError("Not authorized to modify this task")
    return task


def complete_task(
    task_id: int,
    authenticated_student_id: str,
    user_token: Optional[str] = None,
) -> Optional[Task]:
    existing = _get_owned_task(task_id, authenticated_student_id, user_token=user_token)
    if not existing:
        return None

    encoded_id = _encode_filter_value(str(task_id))
    encoded_student = _encode_filter_value(authenticated_student_id)
    updated = supabase_client.update(
        "tasks",
        query=f"id=eq.{encoded_id}&student_id=eq.{encoded_student}",
        data={"status": "completed"},
        user_token=user_token,
    )
    if not updated:
        return None
    return Task(**updated[0])


def delete_task(
    task_id: int,
    authenticated_student_id: str,
    user_token: Optional[str] = None,
) -> bool:
    existing = _get_owned_task(task_id, authenticated_student_id, user_token=user_token)
    if not existing:
        return False

    encoded_id = _encode_filter_value(str(task_id))
    encoded_student = _encode_filter_value(authenticated_student_id)
    deleted = supabase_client.delete(
        "tasks",
        query=f"id=eq.{encoded_id}&student_id=eq.{encoded_student}",
        user_token=user_token,
    )
    return bool(deleted)


def get_overall_average(
    authenticated_student_id: str,
    user_token: Optional[str] = None,
) -> dict:
    """Fetch real-time overall grade average and graded count for the authenticated student."""
    rows = supabase_client.rpc(
        "get_student_overall_average",
        params={"p_student_id": authenticated_student_id},
        user_token=user_token,
    )
    if not rows:
        return {"overall_average": None, "graded_count": 0}
    row = rows[0]
    return {
        "overall_average": row.get("overall_average"),
        "graded_count": row.get("graded_count", 0),
    }


def get_course_grade_distribution(
    authenticated_student_id: str,
    user_token: Optional[str] = None,
) -> list[dict]:
    """Fetch real-time per-course grade averages and score distribution buckets."""
    rows = supabase_client.rpc(
        "get_course_grade_distribution",
        params={"p_student_id": authenticated_student_id},
        user_token=user_token,
    )
    return rows or []
