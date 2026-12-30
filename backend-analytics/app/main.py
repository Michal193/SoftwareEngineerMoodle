"""backend-analytics - Analytics & Notifications.
Layers: api/ (HTTP routes) -> services/ (business logic) -> data/ (Supabase access).
"""
import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
from app.services import assignment_reminder_service, at_risk_scanner_service

SERVICE_NAME = os.getenv("SERVICE_NAME", "backend-analytics")


@asynccontextmanager
async def lifespan(app: FastAPI):
    background_tasks: list[asyncio.Task] = []
    if at_risk_scanner_service.is_at_risk_scan_enabled():
        background_tasks.append(
            asyncio.create_task(
                at_risk_scanner_service.run_periodic_at_risk_scan(),
                name="at-risk-scan",
            )
        )
    if assignment_reminder_service.is_reminder_job_enabled():
        background_tasks.append(
            asyncio.create_task(
                assignment_reminder_service.run_scheduled_assignment_reminders(),
                name="assignment-deadline-reminders",
            )
        )
    try:
        yield
    finally:
        for task in background_tasks:
            task.cancel()
        for task in background_tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="backend-analytics",
    description="Analytics & Notifications",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router, prefix="/api/analytics")


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME}
