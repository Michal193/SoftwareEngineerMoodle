import asyncio

import httpx

from app.data import courses_client


class NoPracticeMaterial(Exception):
    pass


async def source_text(course_id: str, topic_id: str | None, token: str) -> str:
    materials = await courses_client.get(courses_client.materials_url(course_id), token)
    selected = [
        material for material in materials
        if topic_id is None or (material.get("topic") or {}).get("id") == topic_id
    ]
    # Fetch a bounded sample so the total source stays within the model budget.
    selected = selected[:6]
    if not selected:
        raise NoPracticeMaterial

    async def read(material):
        try:
            result = await courses_client.get(courses_client.material_url(course_id, material["id"]), token)
        except httpx.HTTPStatusError as error:
            if error.response.status_code in (413, 415, 422):
                return ""
            raise
        text = result["text"]
        if not isinstance(text, str):
            raise ValueError("Invalid course content")
        if not text.strip():
            return ""
        return f"{material['title']}\n{text[:7000]}"

    texts = await asyncio.gather(*(read(material) for material in selected), return_exceptions=True)
    for value in texts:
        if isinstance(value, BaseException):
            raise value
    source = "\n\n".join(text for text in texts if text)
    if not source:
        raise NoPracticeMaterial
    return source
