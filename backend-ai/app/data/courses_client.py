import os
from urllib.parse import quote

import httpx


def materials_url(course_id: str) -> str:
    return f"/courses/{quote(course_id, safe='')}/materials"


def material_url(course_id: str, material_id: str) -> str:
    return f"{materials_url(course_id)}/{quote(material_id, safe='')}/text"


async def get(path: str, token: str):
    base = os.getenv("COURSES_SERVICE_URL", "http://backend-courses:8001").rstrip("/")
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get(
            f"{base}/api/courses/student{path}", headers={"Authorization": f"Bearer {token}"},
        )
    response.raise_for_status()
    return response.json()
