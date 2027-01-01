"""backend-courses - Course Content & Assignments.
Layers: api/ (HTTP routes) -> services/ (business logic) -> data/ (Supabase access).
"""
import logging
import os

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.routes import router
from app.api.learning_materials import router as learning_materials_router
from app.api.course_admin import router as course_admin_router
from app.api.grade_audit_routes import router as grade_audit_router
from app.api.quiz_grade_routes import router as quiz_grade_router
from app.api.quiz_publish_routes import router as quiz_publish_router
from app.api.quiz_taking_routes import router as quiz_taking_router

SERVICE_NAME = os.getenv("SERVICE_NAME", "backend-courses")
logger = logging.getLogger("uvicorn.error")  # shows up in `docker compose logs`

app = FastAPI(title="backend-courses", description="Course Content & Assignments")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)
# Before the main router: /quizzes/published must not be read as a quiz id.
app.include_router(quiz_publish_router, prefix="/api/courses")
app.include_router(router, prefix="/api/courses")
app.include_router(quiz_taking_router, prefix="/api/courses")
app.include_router(quiz_grade_router, prefix="/api/courses")
app.include_router(grade_audit_router, prefix="/api/courses")
app.include_router(learning_materials_router, prefix="/api/courses")
app.include_router(course_admin_router, prefix="/api/courses")


# AB#280: the last safety net, for errors that a route did not handle itself.
# The details go only to the server log; the client gets a short, clean answer.
@app.exception_handler(httpx.HTTPError)
async def dependency_unavailable(request: Request, error: httpx.HTTPError):
    """Another server (Supabase or a service) is down, too slow or answered with an error."""
    logger.error("%s %s: dependency failed (%s)", request.method, request.url.path, type(error).__name__)
    return JSONResponse(status_code=503, content={"detail": "Service temporarily unavailable"})


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    # uvicorn also writes the full traceback to the server log.
    logger.error("%s %s: unexpected %s", request.method, request.url.path, type(error).__name__)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME}
