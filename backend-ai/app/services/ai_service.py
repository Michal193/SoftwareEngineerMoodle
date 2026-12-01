
import os
import httpx


def ping() -> dict:
    return {"domain": "ai", "pong": True}


async def generate_summary(text: str) -> str:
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
                            "material in Hebrew using clear paragraphs "
                            "and key points:\n\n" + text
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

    return data["candidates"][0]["content"]["parts"][0]["text"]
