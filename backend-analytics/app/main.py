"""backend-analytics - Analytics & Notifications.
Layers: api/ (HTTP routes) -> services/ (business logic) -> data/ (Supabase access).
"""
import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
from app.services import at_risk_scanner_service

SERVICE_NAME = os.getenv("SERVICE_NAME", "backend-analytics")


@asynccontextmanager
async def lifespan(app: FastAPI):
    scan_task = None
    if at_risk_scanner_service.is_at_risk_scan_enabled():
        scan_task = asyncio.create_task(
            at_risk_scanner_service.run_periodic_at_risk_scan(),
            name="at-risk-scan",
        )
    try:
        yield
    finally:
        if scan_task is not None:
            scan_task.cancel()
            try:
                await scan_task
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
