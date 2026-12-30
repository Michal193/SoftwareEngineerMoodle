"""Data layer: the ai_feedback table (task 157).

Every request is sent with the anon key AND the user's own token, so the RLS
policies of supabase/202612160002_ai_feedback.sql decide what she may read or change.
"""
import httpx

from app.data.supabase_client import _config


def _request(method: str, path: str, token: str, **kwargs):
    url, key = _config()
    headers = {"apikey": key, "Authorization": f"Bearer {token}", "Prefer": "return=representation"}
    response = getattr(httpx, method)(f"{url}/rest/v1/{path}", headers=headers, timeout=10, **kwargs)
    response.raise_for_status()
    return response.json()


def is_course_staff(token: str, course_id: str) -> bool:
    return _request("post", "rpc/is_course_staff", token, json={"p_course_id": course_id}) is True


def list_feedback(token: str, filters: dict) -> list:
    params = {"select": "*", "order": "created_at.desc,id.desc", **filters}
    return _request("get", "ai_feedback", token, params=params)


def insert_feedback(token: str, row: dict) -> list:
    return _request("post", "ai_feedback", token, json=row)


def update_feedback(token: str, feedback_id: int, changes: dict) -> list:
    return _request("patch", "ai_feedback", token, params={"id": f"eq.{feedback_id}"}, json=changes)

def list_submission_feedback(token: str, filters: dict) -> list:
    params = {"select": "*", "order": "created_at.desc,id.desc", **filters}
    return _request("get", "submission_feedback", token, params=params)


def list_feedback_attachments(token: str, feedback_ids: list[int]) -> list:
    if not feedback_ids:
        return []
    ids_csv = ",".join(str(int(fid)) for fid in feedback_ids)
    params = {
        "select": "*",
        "feedback_id": f"in.({ids_csv})",
        "order": "created_at.asc,id.asc",
    }
    return _request("get", "feedback_attachments", token, params=params)