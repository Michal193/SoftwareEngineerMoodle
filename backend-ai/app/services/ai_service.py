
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


async def generate_summary(text: str, detail_level: DetailLevel = "detailed") -> str:
    api_key = os.getenv("GOOGLE_AI_KEY")

    if not api_key:
        raise RuntimeError("GOOGLE_AI_KEY is missing")

    model = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")

    url = (
        "https://generativelanguage.googleapis.com"
        f"/v1beta/models/{model}:generateContent"
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "Summarize the following educational "
                            "material in Hebrew. "
                            f"{SUMMARY_INSTRUCTIONS[detail_level]}\n\n{text}"
                        )
                    }
                ]
            }
        ]
    }

    async with httpx.AsyncClient(timeout=25.0) as client:
        response = await client.post(
            url,
            headers={"x-goog-api-key": api_key},
            json=payload
        )

        response.raise_for_status()
        data = response.json()

    parts = data["candidates"][0]["content"]["parts"]
    summary = "\n".join(
        part["text"] for part in parts
        if not part.get("thought") and isinstance(part.get("text"), str)
    ).strip()
    if not summary:
        raise ValueError("Gemini returned no summary text")
    return summary
