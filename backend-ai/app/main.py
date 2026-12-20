"""backend-ai - AI Smart Assistant.
Layers: api/ (HTTP routes) -> services/ (business logic) -> data/ (Supabase access).
"""
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
from app.api.feedback_routes import router as feedback_router
from app.api.practice_routes import router as practice_router
from app.api.student_content import router as student_content_router
from app.api.submission_routes import router as submission_router

SERVICE_NAME = os.getenv("SERVICE_NAME", "backend-ai")

app = FastAPI(title="backend-ai", description="AI Smart Assistant")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router, prefix="/api/ai")
app.include_router(feedback_router, prefix="/api/ai")
app.include_router(practice_router, prefix="/api/ai")
app.include_router(student_content_router, prefix="/api/ai")
app.include_router(submission_router, prefix="/api/ai")


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME}
