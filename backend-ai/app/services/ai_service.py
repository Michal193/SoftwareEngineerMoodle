import os
from typing import Literal

import httpx

DetailLevel = Literal["short", "detailed"]
SUMMARY_INSTRUCTIONS = {
    "short": "Write a short, concise summary covering only the main ideas.",
    "detailed": (
        "Write a detailed, structured summary with explanations of the main topics. "
        "Use clear paragraphs and key points."
    ),
}


def ping() -> dict:
    return {"domain": "ai", "pong": True}


async def generate_text(prompt: str, json_output: bool = False) -> str:
    """Send one prompt to Gemini and return the text of the answer.

    Shared by the summaries (generate_summary) and the practice review.
    Raises an exception when the key is missing, the call fails or the answer
    is empty/blocked. Callers decide how to handle the failure.
    """
    api_key = os.getenv("GOOGLE_AI_KEY")

    if not api_key:
        raise RuntimeError("GOOGLE_AI_KEY is missing")

    model = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")

    url = (
        "https://generativelanguage.googleapis.com"
        f"/v1beta/models/{model}:generateContent"
    )

    payload = {"contents": [{"parts": [{"text": prompt}]}]}

    if json_output:
        payload["generationConfig"] = {"responseMimeType": "application/json"}

    async with httpx.AsyncClient(timeout=25.0) as client:
        response = await client.post(
            url,
            headers={"x-goog-api-key": api_key},
            json=payload
        )

        response.raise_for_status()
        data = response.json()

    parts = data["candidates"][0]["content"]["parts"]
    text = "\n".join(
        part["text"] for part in parts
        if not part.get("thought") and isinstance(part.get("text"), str)
    ).strip()
    if not text:
        raise ValueError("Gemini returned no text")
    return text


async def generate_summary(text: str, detail_level: DetailLevel = "detailed") -> str:
    return await generate_text(
        "Summarize the following educational "
        "material in Hebrew. "
        f"{SUMMARY_INSTRUCTIONS[detail_level]}\n\n{text}"
    )
